from __future__ import annotations

import json
import logging
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from .config import get_settings
from .history.db import HistoryDB
from .llm.client import LLMClient
from .topics.script_writer import edit_script
from .pipeline import Pipeline

log = logging.getLogger(__name__)

MAX_EDIT_ITERATIONS = 3


def list_runs(runs_root: Path) -> list[Path]:
    """Run-директории (с run.json), новые сверху."""
    if not runs_root.is_dir():
        return []
    out = [
        p for p in runs_root.iterdir()
        if p.is_dir() and (p / "run.json").is_file()
    ]
    out.sort(key=lambda p: (p / "run.json").stat().st_mtime, reverse=True)
    return out


def _read_run(run_dir: Path) -> dict:
    p = run_dir / "run.json"
    if not p.is_file():
        raise RuntimeError(f"run.json не найден: {p}")
    return json.loads(p.read_text(encoding="utf-8"))


def _atomic_write_json(path: Path, data) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _print_summary(run_dir: Path, state: dict) -> None:
    sb = state.get("storyboard") or {}
    scenes = sb.get("scenes") or []
    video_id = state.get("video_id") or "?"
    final = run_dir / "final.mp4"
    print()
    print("=" * 64)
    print(f"RUN:      {run_dir}")
    print(f"video_id: {video_id}")
    print(f"title:    {sb.get('title', '?')}")
    print(f"scenes:   {len(scenes)}")
    if final.is_file():
        mb = final.stat().st_size / (1024 * 1024)
        print(f"final:    ✓ {final}  ({mb:.1f} MB)")
    else:
        print(f"final:    ✗ отсутствует  ({final})")
    print("=" * 64)
    for i, sc in enumerate(scenes, start=1):
        print(f"  {i}. {sc.get('scene_id')} — {sc.get('title', '?')}")
        nar = (sc.get("narration") or "")[:100]
        print(f"     {nar}")
    print()


def _edit_log_path(run_dir: Path) -> Path:
    return run_dir / "review_edit_log.json"


def _append_edit_log(run_dir: Path, entry: dict) -> None:
    p = _edit_log_path(run_dir)
    log_data: list[dict] = []
    if p.is_file():
        try:
            log_data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            log_data = []
    log_data.append(entry)
    p.write_text(json.dumps(log_data, ensure_ascii=False, indent=2), encoding="utf-8")


def _smart_rebuild(run_dir: Path, video_id: str, scripts_dir: Path) -> list[str]:
    """После edit — найти изменившиеся сцены и сбросить только их кэш.
    Возвращает список изменившихся scene_id.
    """
    state = _read_run(run_dir)
    old_sb = state.get("storyboard") or {}
    old_by_id = {s.get("scene_id"): s for s in (old_sb.get("scenes") or []) if isinstance(s, dict)}

    new_sb_path = scripts_dir / video_id / "storyboard.json"
    new_sb = json.loads(new_sb_path.read_text(encoding="utf-8"))
    new_scenes = new_sb.get("scenes") or []

    changed: list[str] = []
    for sc in new_scenes:
        sid = sc.get("scene_id")
        if not sid:
            continue
        old = old_by_id.get(sid)
        if not old:
            changed.append(sid)
            continue
        # полное сравнение — покрывает goal, key_points, target_duration_ms, visual_hint, narration, title
        if old != sc:
            changed.append(sid)

    # ловим удалённые сцены (были в old, нет в new)
    new_ids = {sc.get("scene_id") for sc in new_scenes if isinstance(sc, dict)}
    for sid in old_by_id:
        if sid and sid not in new_ids:
            changed.append(sid)

    # обновить storyboard в state, сбросить plans changed scenes
    state["storyboard"] = new_sb
    
    # обновить storyboard в state, сбросить plans changed scenes
    state["storyboard"] = new_sb
    scenes_state = state.get("scenes") or {}
    for sid in changed:
        scenes_state.pop(sid, None)
    state["scenes"] = scenes_state
    _atomic_write_json(run_dir / "run.json", state)

    # удалить scene dirs changed scenes (WAV + render пересоздадутся)
    for sid in changed:
        sdir = run_dir / "scenes" / sid
        if sdir.is_dir():
            shutil.rmtree(sdir, ignore_errors=True)

    log.info("smart_rebuild: changed scenes = %s", changed)
    return changed


def review_run(run_dir: Path) -> str:
    """Интерактивный review. Возвращает: accept | reject | skip | quit."""
    s = get_settings()
    db = HistoryDB(s.db_path)
    llm = LLMClient()
    scripts_dir = s.root / "output" / "scripts"

    edit_count = 0

    while True:
        state = _read_run(run_dir)
        video_id = state.get("video_id")
        run_id = state.get("run_id")
        _print_summary(run_dir, state)

        print("Действия:")
        print("  [A] accept — принять (тема → accepted, больше не выбирать)")
        print("  [R] reject — отклонить (тема → human_rejected)")
        print(f"  [E] edit   — правка через LLM (использовано {edit_count}/{MAX_EDIT_ITERATIONS})")
        print("  [O] open   — открыть final.mp4 в проводнике")
        print("  [S] skip   — пропустить без изменений")
        print("  [Q] quit")
        print()

        choice = input("Выбор: ").strip().lower()

        if choice in ("q", "quit"):
            return "quit"

        if choice in ("s", "skip"):
            return "skip"

        if choice in ("o", "open"):
            final = run_dir / "final.mp4"
            if final.is_file():
                subprocess.Popen(["explorer", str(final)])
            else:
                print(f"✗ final.mp4 не найден: {final}")
            continue

        if choice in ("a", "accept"):
            if video_id and video_id != "?":
                db.set_video_status(video_id, "accepted",
                                    notes=f"accepted {run_dir.name}")
                print(f"\n✓ Принято. video_id={video_id} → accepted")
            else:
                print("\n✓ Принято (video_id не сохранён в run.json — в БД не записано).")
            if run_id:
                try:
                    db.add_review(int(run_id), "accept")
                except Exception as _exc:
                    log.warning("add_review(accept) failed: %s", _exc)
            return "accept"

        if choice in ("r", "reject"):
            reason = input("Причина (опционально, Enter — пропустить): ").strip()
            if video_id and video_id != "?":
                db.set_video_status(
                    video_id, "human_rejected",
                    notes=(reason or "rejected by human")[:300],
                )
                print(f"\n✓ Отклонено. video_id={video_id} → human_rejected")
            else:
                print("\n✓ Отклонено (video_id не сохранён — в БД не записано).")
            if run_id:
                try:
                    db.add_review(int(run_id), "reject", prompt=reason or None)
                except Exception as _exc:
                    log.warning("add_review(reject) failed: %s", _exc)
            return "reject"

        if choice in ("e", "edit"):
            if edit_count >= MAX_EDIT_ITERATIONS:
                print(f"\n✗ Лимит edit-итераций ({MAX_EDIT_ITERATIONS}) исчерпан.")
                print("  Доступно только [A]ccept или [R]reject.")
                continue

            if not video_id or video_id == "?":
                print("\n✗ Edit недоступен: в run.json нет video_id.")
                print("  Edit работает для run'ов, запущенных с --storyboard из output/scripts/<video_id>/.")
                continue

            sb_path = scripts_dir / video_id / "storyboard.json"
            if not sb_path.is_file():
                print(f"\n✗ Storyboard не найден: {sb_path}")
                continue

            prompt = input("\nЧто изменить? (промпт для LLM): ").strip()
            if not prompt:
                continue

            print("\n⏳ LLM правит storyboard (1 MWS-запрос)...")
            try:
                result = edit_script(llm, video_id, prompt, scripts_dir=scripts_dir)
            except Exception as exc:
                print(f"\n✗ Ошибка LLM: {exc}")
                continue

            edit_count += 1
            new_sb = result["storyboard"]
            print(f"\n✓ Storyboard обновлён: {result['path']}")
            print(f"  backup: {result['backup']}")
            print(f"  scenes: {len(new_sb.get('scenes') or [])}")

            # определить изменившиеся сцены
            try:
                changed = _smart_rebuild(run_dir, video_id, scripts_dir)
            except Exception as exc:
                print(f"\n✗ Не удалось определить изменившиеся сцены: {exc}")
                continue

            print(f"  изменилось сцен: {len(changed)} → {changed or '(нет)'}")

            _append_edit_log(run_dir, {
                "iteration": edit_count,
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "prompt": prompt,
                "scenes_before": len(state.get("storyboard", {}).get("scenes") or []),
                "scenes_after": len(new_sb.get("scenes") or []),
                "changed_scenes": changed,
                "title": new_sb.get("title"),
            })

            if run_id:
                try:
                    db.add_review(
                        int(run_id), "edit",
                        prompt=prompt,
                        response=json.dumps(new_sb, ensure_ascii=False)[:2000],
                    )
                except Exception as _exc:
                    log.warning("add_review(edit) failed: %s", _exc)
                    
            if not changed:
                print("\n✓ Сцены не изменились (LLM вернула тот же storyboard).")
                print("  Пересборка не требуется. Возврат в review.\n")
                continue

            print(f"\n⚠ Пересборка: {len(changed)} MWS-запросов (Scene Director на сцену)")
            print(f"  + Kokoro TTS + HyperFrames для {len(changed)} сцен")
            confirm = input("Пересобрать? [y/N]: ").strip().lower()
            if confirm != "y":
                print("Отмена. Storyboard сохранён, но run не пересобран.")
                continue

            print("\n⏳ Пересборка...")
            try:
                pipeline = Pipeline()
                final = pipeline.run(
                    topic=new_sb.get("title", ""),
                    run_dir=run_dir,
                    storyboard_path=Path(result["path"]),
                    video_id=video_id,
                )
                print(f"\n✓ Пересобрано: {final}")
            except Exception as exc:
                print(f"\n✗ Ошибка пересборки: {exc}")
                continue

            print("\n↻ Возвращаемся к review...\n")
            continue

        print(f"Не понял: {choice!r}. Введи A, R, E, O, S или Q.")