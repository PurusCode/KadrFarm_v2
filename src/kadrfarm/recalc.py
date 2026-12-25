from __future__ import annotations

import json
import logging
from pathlib import Path

import click

from .director.scene_director import _coerce_shot
from .llm.schemas import SceneCompositionPlan

log = logging.getLogger(__name__)


def recalc_run(run_dir: Path, *, only: tuple[str, ...] | None = None) -> list[str]:
    """Применить coercion к существующим планам в run.json (без вызова LLM).

    Удаляет .mp4 и .html_hash указанных сцен — при следующем `run --resume`
    они пересоберутся. WAV (Kokoro) не трогаем — уже синтезированы.
    """
    run_json = run_dir / "run.json"
    if not run_json.is_file():
        raise click.ClickException(f"run.json не найден: {run_json}")

    state = json.loads(run_json.read_text(encoding="utf-8"))
    scenes = state.get("scenes") or {}

    affected: list[str] = []
    for scene_id, scene_state in scenes.items():
        if only and scene_id not in only:
            continue
        if scene_state.get("status") != "ok":
            continue
        plan = scene_state.get("plan")
        if not isinstance(plan, dict):
            continue

        plan_coerced = dict(plan)
        shots = plan.get("shots")
        if isinstance(shots, list):
            plan_coerced["shots"] = [
                _coerce_shot(s, i) for i, s in enumerate(shots)
            ]

        try:
            validated = SceneCompositionPlan.model_validate(plan_coerced)
        except Exception as exc:
            click.echo(f"[skip] {scene_id}: validation failed: {exc}", err=True)
            continue

        scene_state["plan"] = validated.model_dump(mode="json")
        affected.append(scene_id)

    run_json.write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # удалить mp4 и html_hash указанных сцен — они пересоберутся
    for scene_id in affected:
        sdir = run_dir / "scenes" / scene_id / "render"
        if not sdir.is_dir():
            continue
        for f in sdir.glob("*.mp4"):
            try:
                f.unlink()
            except OSError:
                pass
        for f in sdir.glob(".*.html_hash"):
            try:
                f.unlink()
            except OSError:
                pass

    return affected