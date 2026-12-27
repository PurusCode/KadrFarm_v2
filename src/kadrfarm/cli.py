import json
import logging
import sys
from pathlib import Path
import click
from rich.logging import RichHandler
from .config import get_settings
from .pipeline import Pipeline
from .history.db import HistoryDB


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(message)s",
        handlers=[RichHandler(show_time=True, show_path=False)],
    )


@click.group()
def main():
    """KadrFarm v2 — локальная фабрика видео."""


@main.command()
@click.option("--storyboard", type=click.Path(exists=True, dir_okay=False),
              help="JSON storyboard. Если не задан — сгенерируется по --topic.")
@click.option("--topic", type=str, default=None, help="Тема для генерации storyboard.")
@click.option("--run-dir", type=click.Path(), required=True)
@click.option("--scenes", type=int, default=None,
              help="Количество сцен. Если не задано — LLM решает сам (обычно 4–10).")
@click.option("-v", "--verbose", is_flag=True)
def run(storyboard, topic, run_dir, scenes, verbose):
    """Полный прогон: storyboard → планы → TTS → HyperFrames → MP4."""
    _setup_logging(verbose)
    p = Pipeline()
    final = p.run(
        topic=topic or "",
        run_dir=Path(run_dir),
        target_scenes=scenes,
        storyboard_path=Path(storyboard) if storyboard else None,
    )
    click.echo(f"Готово: {final}")


@main.command()
def doctor():
    """Проверка окружения."""
    import shutil
    s = get_settings()
    ok = True
    for name, path in [("ffmpeg", s.ffmpeg_path), ("ffprobe", s.ffprobe_path)]:
        found = shutil.which(path)
        click.echo(f"{name}: {'OK ' + found if found else 'NOT FOUND'}")
        ok = ok and bool(found)
    hf = shutil.which("npx")
    click.echo(f"npx: {'OK ' + hf if hf else 'NOT FOUND (нужен для HyperFrames)'}")
    ok = ok and bool(hf)
    sys.exit(0 if ok else 1)


# ---------------------------------------------------------------------------
# history
# ---------------------------------------------------------------------------

@main.group()
def history():
    """История тем: что уже сделано, что отклонено."""


def _db() -> HistoryDB:
    return HistoryDB(get_settings().db_path)


@history.command("list")
@click.option("--status", type=str, default=None,
              help="Фильтр: pending|picked|produced|accepted|human_rejected|rejected_filter")
@click.option("--limit", type=int, default=30)
def history_list(status, limit):
    """Показать записанные в историю видео."""
    db = _db()
    rows = db.list_videos(status=status, limit=limit)
    if not rows:
        click.echo("История пуста.")
        return
    for r in rows:
        views = r.get("views") or "?"
        ch = r.get("channel") or "?"
        click.echo(
            f"[{r['status']:>16}] {r['video_id']:<14} {r['title'][:64]!r}  "
            f"(views={views}, {ch})"
        )


@history.command("runs")
@click.option("--status", type=str, default=None)
def history_runs(status):
    """Показать прогоны (runs) — что уже сделано."""
    db = _db()
    rows = db.list_runs(status=status)
    if not rows:
        click.echo("Прогонов пока нет.")
        return
    for r in rows:
        click.echo(
            f"#{r['run_id']:<4} [{r['status']:>16}] {r['topic'][:48]!r}  "
            f"dir={r['run_dir']}  final={r['final_mp4']}"
        )


@history.command("add")
@click.option("--video-id", required=True)
@click.option("--title", required=True)
@click.option("--channel", default="")
@click.option("--views", type=int, default=None)
@click.option("--duration", "duration_sec", type=int, default=None)
@click.option("--status", default="pending")
def history_add(video_id, title, channel, views, duration_sec, status):
    """Добавить видео вручную (для теста или ручного ввода тем)."""
    db = _db()
    db.upsert_video(
        video_id=video_id, title=title, channel=channel,
        views=views, duration_sec=duration_sec, status=status,
    )
    click.echo(f"OK: {video_id} — {title!r}")


@history.command("forget")
@click.argument("video_id")
def history_forget(video_id):
    """Удалить видео из истории (чтобы можно было сделать снова)."""
    db = _db()
    n = db.delete_video(video_id)
    if n == 0:
        click.echo(f"Видео {video_id} не найдено.")
    else:
        click.echo(f"Видео {video_id} удалено из истории.")


@history.command("check-duplicate")
@click.argument("title")
@click.option("--threshold", type=float, default=0.85)
def history_check_duplicate(title, threshold):
    """Проверить, не делали ли уже похожий ролик."""
    db = _db()
    matches = db.find_similar_accepted(title, threshold=threshold)
    if not matches:
        click.echo("Дубликатов не найдено — тему можно брать.")
        return
    click.echo(f"Найдено {len(matches)} похожих:")
    for m in matches:
        click.echo(f"  {m['video_id']}  {m['title']!r}")

# ---------------------------------------------------------------------------
# fetch (Topic Scout)
# ---------------------------------------------------------------------------

@main.command()
@click.option("--regions", type=str, default=None,
              help="Регионы через запятую. Дефолт: US,GB,DE,FR,ES,JP,KR,IN,BR,RU")
@click.option("--categories", type=str, default=None,
              help="Категории через запятую. Дефолт: 27,28,26 "
                   "(Education, Science&Tech, Howto)")
@click.option("--min-dur", type=int, default=180, help="Мин. длительность, сек")
@click.option("--max-dur", type=int, default=1200, help="Макс. длительность, сек")
@click.option("--max-results", type=int, default=50, help="Сколько на запрос")
@click.option("--dry-run", is_flag=True, help="Не писать в БД, только показать")
def fetch(regions, categories, min_dur, max_dur, max_results, dry_run):
    """Topic Scout: mostPopular по категориям и регионам → в историю."""
    _setup_logging(False)
    from .topics.scout import (
        scout_into_db, require_api_key, DEFAULT_REGIONS, DEFAULT_CATEGORIES
    )
    api_key = require_api_key()
    regs: tuple[str, ...] = DEFAULT_REGIONS
    if regions:
        regs = tuple(x.strip().upper() for x in regions.split(",") if x.strip())
    cats: tuple[int, ...] = DEFAULT_CATEGORIES
    if categories:
        cats = tuple(int(x.strip()) for x in categories.split(",") if x.strip())

    db = _db()
    stats = scout_into_db(
        db, api_key=api_key, regions=regs, categories=cats,
        min_duration=min_dur, max_duration=max_dur,
        max_results=max_results, dry_run=dry_run,
    )
    prefix = "[DRY] " if dry_run else ""
    click.echo(
        f"{prefix}requests={stats['requests']}  fetched={stats['fetched']}  "
        f"unique={stats['unique']}  added_new={stats['added_new']}  "
        f"updated={stats['updated_existing']}  skipped={stats['skipped']}"
    )

# ---------------------------------------------------------------------------
# pick (Topic Picker)
# ---------------------------------------------------------------------------

@main.command()
@click.option("--max-candidates", type=int, default=30,
              help="Сколько pending-кандидатов показывать LLM")
@click.option("--min-views", type=int, default=0,
              help="Минимум просмотров для кандидата")
@click.option("--json", "as_json", is_flag=True,
              help="Печатать результат в JSON")
def pick(max_candidates, min_views, as_json):
    """Topic Picker: LLM выбирает одну тему из pending."""
    _setup_logging(False)
    from .topics.picker import pick_topic
    from .llm.client import LLMClient

    db = _db()
    llm = LLMClient()
    try:
        row = pick_topic(llm, db, max_candidates=max_candidates, min_views=min_views)
    except Exception as exc:
        click.echo(f"PICKER ERROR: {exc}", err=True)
        sys.exit(1)

    if row is None:
        click.echo("Нет pending-кандидатов. Сначала запусти: kadrfarm fetch")
        return

    if as_json:
        click.echo(json.dumps(row, ensure_ascii=False, indent=2))
        return

    click.echo("")
    click.echo("=" * 60)
    click.echo("ВЫБРАННАЯ ТЕМА")
    click.echo("=" * 60)
    click.echo(f"video_id: {row['video_id']}")
    click.echo(f"title:    {row['title']!r}")
    click.echo(f"channel:  {row.get('channel') or '?'}")
    click.echo(f"views:    {row.get('views') or '?'}")
    click.echo("")
    click.echo(f"topic_ru: {row.get('picked_topic_ru')}")
    click.echo(f"angle_ru: {row.get('picked_angle_ru')}")
    click.echo(f"rationale: {row.get('picked_rationale')}")
    click.echo("")
    click.echo("Дальше: kadrfarm history list --status rejected_filter (что отсеяно)")    

@history.command("reset-rejected")
def history_reset_rejected():
    """Сбросить все rejected_filter → pending.
    Полезно, если Picker перестаралась с отклонениями.
    """
    db = _db()
    n = db.reset_rejected()
    if n == 0:
        click.echo("Нечего сбрасывать: rejected_filter пуст.")
    else:
        click.echo(f"Восстановлено rejected_filter → pending: {n}")    

# ---------------------------------------------------------------------------
# transcript
# ---------------------------------------------------------------------------

@main.command()
@click.argument("video_id")
@click.option("--languages", type=str, default=None,
              help="Языки через запятую. Дефолт: ru,en,de,ja,ko,fr,es,it,pt")
@click.option("--force", is_flag=True, help="Перезаписать существующий файл")
def transcript(video_id, languages, force):
    """Скачать субтитры YouTube для video_id в output/transcripts/."""
    _setup_logging(False)
    from .topics.transcript import (
        fetch_transcript, save_transcript, load_transcript, DEFAULT_LANGUAGES,
    )
    from .config import get_settings

    s = get_settings()
    out_dir = s.root / "output" / "transcripts"

    existing = None if force else load_transcript(video_id, out_dir)
    if existing:
        click.echo(
            f"Уже скачано: {out_dir / (video_id + '.json')} "
            f"({existing['total_chars']} символов, язык={existing['language']})"
        )
        return

    langs: tuple[str, ...] = DEFAULT_LANGUAGES
    if languages:
        langs = tuple(x.strip().lower() for x in languages.split(",") if x.strip())

    try:
        t = fetch_transcript(video_id, languages=langs)
    except Exception as exc:
        click.echo(f"TRANSCRIPT ERROR: {exc}", err=True)
        sys.exit(1)

    path = save_transcript(t, out_dir)
    click.echo(f"OK: {path}")
    click.echo(f"  language:  {t['language']}  generated: {t['is_generated']}")
    click.echo(f"  segments:  {len(t['segments'])}")
    click.echo(f"  chars:     {t['total_chars']}")
    click.echo(f"  preview:   {t['text'][:200]!r}")

# ---------------------------------------------------------------------------
# enrich (official sources — DuckDuckGo + fetch, 0 MWS)
# ---------------------------------------------------------------------------

@main.command("enrich")
@click.argument("video_id")
@click.option("--max-facts", type=int, default=5, help="Максимум источников")
@click.option("--no-fetch", is_flag=True, help="Только DDG snippets, без загрузки страниц")
def cmd_enrich(video_id, max_facts, no_fetch):
    """Enrich: официальные источники (DuckDuckGo + fetch). 0 MWS — только web."""
    _setup_logging(False)
    from .topics.enrich import enrich, format_enrich_context

    s = get_settings()
    t_path = s.root / "output" / "transcripts" / f"{video_id}.json"
    if not t_path.is_file():
        raise click.ClickException(f"Транскрипт не найден: {t_path}")

    transcript = json.loads(t_path.read_text(encoding="utf-8"))
    transcript_text = transcript.get("text") or ""

    db = _db()
    video = db.get_video(video_id)
    topic_ru = (video or {}).get("picked_topic_ru") or ""

    if not topic_ru:
        click.echo("⚠ topic_ru пуст для этого video_id — enrich будет по транскрипту")

    er = enrich(
        topic_ru=topic_ru,
        transcript_text=transcript_text,
        max_facts=max_facts,
        fetch_content=not no_fetch,
    )

    click.echo(f"Products: {er.products[:8]}")
    click.echo(f"Domains:  {er.domains[:8]}")
    click.echo(f"Queries:  {er.queries}")
    click.echo("")

    if er.is_empty():
        click.echo("Enrich: 0 facts (нет совпадений на official domains)")
        click.echo("")
        click.echo("Возможные причины:")
        click.echo("  - products не определены (добавь в KNOWN_PRODUCTS в enrich.py)")
        click.echo("  - DDG не находит на site:apple.com (попробуй --no-fetch)")
        click.echo("  - trafilatura не может скачать (Cloudflare) — snippet всё равно полезен")
        return

    ctx = format_enrich_context(er, max_content_chars=1500)
    click.echo(f"Enrich: {len(er.facts)} facts")
    click.echo("=" * 60)
    click.echo(ctx[:4000])
    if len(ctx) > 4000:
        click.echo(f"... (truncated, total {len(ctx)} chars)")


# ---------------------------------------------------------------------------
# script
# ---------------------------------------------------------------------------

@main.command()
@click.argument("video_id")
@click.option("--force", is_flag=True, help="Перезаписать существующий storyboard")
def script(video_id, force):
    """Script Writer: LLM пишет свой русский storyboard по транскрипту."""
    _setup_logging(False)
    from .topics.script_writer import write_script
    from .llm.client import LLMClient
    from .config import get_settings

    s = get_settings()
    transcripts_dir = s.root / "output" / "transcripts"
    scripts_dir = s.root / "output" / "scripts"
    sb_path = scripts_dir / video_id / "storyboard.json"

    if sb_path.is_file() and not force:
        click.echo(f"Уже есть: {sb_path}. Используй --force, чтобы перезаписать.")
        return

    db = _db()
    llm = LLMClient()
    try:
        result = write_script(
            llm, db, video_id,
            transcripts_dir=transcripts_dir,
            scripts_dir=scripts_dir,
        )
    except Exception as exc:
        click.echo(f"SCRIPT ERROR: {exc}", err=True)
        sys.exit(1)

    sb = result["storyboard"]
    click.echo(f"OK: {result['storyboard_path']}")
    click.echo(f"  title:  {sb['title']!r}")
    click.echo(f"  scenes: {len(sb['scenes'])}")
    for i, sc in enumerate(sb["scenes"], start=1):
        click.echo(f"    {i}. {sc['scene_id']} — {sc['title']!r}")
        click.echo(f"       narration: {sc['narration'][:120]}")

# ---------------------------------------------------------------------------
# recalc (применить coercion к существующим планам, без LLM)
# ---------------------------------------------------------------------------

@main.command()
@click.argument("run_dir", type=click.Path(exists=True, file_okay=False))
@click.option("--only", type=str, default=None,
              help="Сцены через запятую (s_002,s_003). Если не задано — все.")
def recalc(run_dir, only):
    """Применить coercion к существующим планам в run.json (без вызова LLM).
    Пересобирает mp4 указанных сцен при следующем run --resume.
    WAV (Kokoro) не трогает — уже синтезированы.
    """
    _setup_logging(False)
    from .recalc import recalc_run

    only_list: tuple[str, ...] | None = None
    if only:
        only_list = tuple(x.strip() for x in only.split(",") if x.strip())

    affected = recalc_run(Path(run_dir), only=only_list)
    if not affected:
        click.echo("Нечего пересчитывать: нет подходящих сцен.")
        return

    click.echo(f"Пересчитаны сцены: {', '.join(affected)}")
    click.echo("")
    click.echo("0 MWS-запросов, Pipeline.run резюмит по run.json")
    click.echo(f"  kadrfarm run --run-dir {run_dir} --storyboard <storyboard.json>")

# ---------------------------------------------------------------------------
# review (human-in-the-loop)
# ---------------------------------------------------------------------------

@main.command()
@click.argument("run_dir", required=False, type=click.Path())
@click.option("--list", "list_only", is_flag=True, help="Только показать доступные runs")
def review(run_dir, list_only):
    """Human-in-the-loop review: accept / reject / edit (до 3 итераций)."""
    _setup_logging(False)
    from .review import list_runs, review_run
    from .config import get_settings

    s = get_settings()
    runs_root = s.root / "output"

    runs = list_runs(runs_root)
    if not runs:
        click.echo(f"Нет run-директорий в {runs_root}")
        return

    if list_only or not run_dir:
        click.echo("Доступные runs (новые сверху):")
        for i, r in enumerate(runs, start=1):
            try:
                st = json.loads((r / "run.json").read_text(encoding="utf-8"))
                title = (st.get("storyboard") or {}).get("title", "?")
                vid = st.get("video_id", "?")
            except Exception:
                title, vid = "?", "?"
            mark = "★" if i == 1 else " "
            click.echo(f" {mark} {i}. {r.name}  [{vid}]  {title[:60]}")

        if list_only:
            return

        if len(runs) == 1:
            chosen = runs[0]
        else:
            choice = click.prompt(
                "Номер run для review (Enter — самый свежий)", default="1"
            ).strip()
            try:
                chosen = runs[int(choice) - 1]
            except (ValueError, IndexError):
                click.echo(f"Неверный выбор: {choice!r}")
                sys.exit(1)
    else:
        chosen = Path(run_dir)
        if not chosen.is_dir():
            click.echo(f"Директория не найдена: {chosen}")
            sys.exit(1)

    result = review_run(chosen)
    click.echo(f"\nReview завершён: {result}")    

# ---------------------------------------------------------------------------
# autopilot
# ---------------------------------------------------------------------------

@main.command()
@click.option("--loop", is_flag=True,
              help="Цикл: повторять, пока есть кандидаты (accept/reject → next).")
@click.option("--fetch", "do_fetch", is_flag=True,
              help="Сначала выполнить fetch (YouTube).")
@click.option("--no-review", is_flag=True,
              help="Не запускать review после run (для Task Scheduler).")
@click.option("--max-candidates", type=int, default=30)
@click.option("--min-views", type=int, default=0)
@click.option("--min-duration-fetch", type=int, default=300)
def autopilot(loop, do_fetch, no_review, max_candidates, min_views, min_duration_fetch):
    """Полный цикл autopilot: fetch → pick → transcript → script → run → review."""
    _setup_logging(False)
    from .autopilot import autopilot_one

    def _one(cycle_idx: int | None = None) -> str:
        if cycle_idx is not None:
            click.echo("")
            click.echo("=" * 64)
            click.echo(f"CYCLE {cycle_idx}")
            click.echo("=" * 64)
        return autopilot_one(
            do_fetch=do_fetch,
            do_review=not no_review,
            max_candidates=max_candidates,
            min_views=min_views,
            min_duration_fetch=min_duration_fetch,
        )

    if not loop:
        result = _one()
        click.echo(f"\n→ result: {result}")
        return

    cycle = 0
    while True:
        cycle += 1
        result = _one(cycle)
        click.echo(f"\n→ cycle {cycle} result: {result}")
        if result in ("skip", "quit", "done_no_review", "blocked", "error"):
            click.echo("Цикл остановлен.")
            break    