from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

import click

from .config import get_settings
from .history.db import HistoryDB
from .llm.client import LLMClient
from .pipeline import Pipeline
from .review import review_run
from .topics.picker import pick_topic
from .topics.script_writer import write_script
from .topics.scout import require_api_key, scout_into_db
from .topics.transcript import fetch_transcript, save_transcript

log = logging.getLogger(__name__)


def _ts() -> str:
    return datetime.now().strftime("%H:%M:%S")


def _p(msg: str) -> None:
    click.echo(f"[{_ts()}] {msg}")


def autopilot_one(
    *,
    do_fetch: bool = False,
    do_review: bool = True,
    max_candidates: int = 30,
    min_views: int = 0,
    min_duration_fetch: int = 300,
) -> str:
    """Один цикл autopilot: (fetch) → pick → transcript → script → run → review.

    Возвращает строку-результат:
      "accept" | "reject" | "skip" | "quit"
      "done_no_review" — run завершён, review пропущен (--no-review)
      "blocked"        — есть непроверенный produced → нужен review
      "error"          — ошибка на каком-то шаге
    """
    s = get_settings()
    db = HistoryDB(s.db_path)
    llm = LLMClient()

    # ---- 0. Проверка состояния ----
    picked_list = db.list_videos(status="picked", limit=1)
    produced_list = db.list_videos(status="produced", limit=1)

    if produced_list:
        video = produced_list[0]
        video_id = video["video_id"]
        run_dir = s.root / "output" / f"autopilot_{video_id}"
        if not do_review:
            _p(f"⚠ Есть непроверенный produced: {video_id}")
            _p(f"  Run готов: {run_dir}")
            _p("  Сначала: kadrfarm review")
            return "blocked"
        if not (run_dir / "run.json").is_file():
            _p(f"✗ produced есть ({video_id}), но run.json не найден: {run_dir}")
            return "error"
        _p(f"→ Есть непроверенный produced: {video_id} — переход к review")
        return review_run(run_dir)

    # ---- 1. fetch (опционально) ----
    if do_fetch:
        _p("⏳ fetch (YouTube mostPopular)...")
        try:
            api_key = require_api_key()
            stats = scout_into_db(
                db, api_key=api_key, min_duration=min_duration_fetch,
            )
            _p(f"✓ fetch: added_new={stats['added_new']} "
               f"updated={stats['updated_existing']} skipped={stats['skipped']}")
        except Exception as exc:
            _p(f"✗ fetch: {exc}")
            return "error"

    # ---- 2. pick (или resume существующего picked) ----
    if picked_list:
        video = picked_list[0]
        video_id = video["video_id"]
        _p(f"→ Продолжаю picked: {video_id} — {video.get('picked_topic_ru')!r}")
    else:
        _p("⏳ pick (LLM выбирает тему)...")
        try:
            video = pick_topic(
                llm, db, max_candidates=max_candidates, min_views=min_views,
            )
        except Exception as exc:
            _p(f"✗ pick: {exc}")
            return "error"
        if not video:
            _p("✗ Нет pending-кандидатов — запусти kadrfarm fetch")
            return "error"
        video_id = video["video_id"]
        _p(f"✓ pick: {video_id} — {video.get('picked_topic_ru')!r}")

    # ---- 3. transcript ----
    transcripts_dir = s.root / "output" / "transcripts"
    t_path = transcripts_dir / f"{video_id}.json"
    if t_path.is_file():
        _p(f"→ transcript уже есть: {t_path.name}")
    else:
        _p("⏳ transcript (youtube-transcript-api)...")
        try:
            t = fetch_transcript(video_id)
            t_path = save_transcript(t, transcripts_dir)
            _p(f"✓ transcript: lang={t['language']} "
               f"generated={t['is_generated']} chars={t['total_chars']}")
        except Exception as exc:
            _p(f"✗ transcript: {exc}")
            try:
                db.set_video_status(
                    video_id, "rejected_filter",
                    notes=f"transcript failed: {exc}"[:300],
                )
            except Exception:
                pass
            return "error"

    # ---- 4. script ----
    scripts_dir = s.root / "output" / "scripts"
    sb_path = scripts_dir / video_id / "storyboard.json"
    if sb_path.is_file():
        _p(f"→ storyboard уже есть: {sb_path.name}")
    else:
        _p("⏳ script (LLM пишет storyboard на русском)...")
        try:
            result = write_script(
                llm, db, video_id,
                transcripts_dir=transcripts_dir,
                scripts_dir=scripts_dir,
            )
            sb = result["storyboard"]
            _p(f"✓ script: {sb['title']!r}, scenes={len(sb['scenes'])}")
        except Exception as exc:
            _p(f"✗ script: {exc}")
            return "error"

    # ---- 5. run ----
    run_dir = s.root / "output" / f"autopilot_{video_id}"
    _p(f"⏳ run → {run_dir.name}")
    try:
        pipeline = Pipeline()
        final = pipeline.run(
            topic="",
            run_dir=run_dir,
            storyboard_path=sb_path,
            video_id=video_id,
        )
        _p(f"✓ run: {final}")
    except Exception as exc:
        _p(f"✗ run: {exc}")
        return "error"

    # помечаем produced — ждёт review
    try:
        db.set_video_status(video_id, "produced", notes=f"run: {run_dir.name}")
    except Exception:
        pass

    # ---- 6. review ----
    if not do_review:
        _p("→ Review пропущен (--no-review).")
        _p(f"→ Позже: kadrfarm review {run_dir.name}")
        return "done_no_review"

    _p("→ Review (human-in-the-loop)...")
    return review_run(run_dir)