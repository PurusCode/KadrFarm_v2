import sys
import json
from pathlib import Path

from kadrfarm.config import get_settings
from kadrfarm.render.mermaid_sketch import render_sketch
from kadrfarm.render.peeps_stage import render_peeps
from kadrfarm.render.undraw_stage import render_undraw

# Корень проекта: src/kadrfarm/sketch_stage.py -> parents[2]
PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _resolve_path(p: str) -> Path:
    """Абсолютный путь — как есть; относительный — ищем от CWD и от корня проекта."""
    path = Path(p)
    if path.is_absolute():
        return path
    for base in (Path.cwd(), PROJECT_ROOT):
        candidate = base / path
        if candidate.exists():
            return candidate
    return path  # вернёт несуществующий — упадём на read_text с понятной ошибкой


def main() -> None:
    if len(sys.argv) < 2:
        print("usage: kadrfarm-sketch <storyboard.json>")
        sys.exit(1)

    # Все относительные пути ассетов — от корня проекта, а не от CWD
    import os
    os.chdir(PROJECT_ROOT)

    sb = _resolve_path(sys.argv[1])
    if not sb.exists():
        print(f"not found: {sb}")
        print(f"cwd was: {Path.cwd()}")
        sys.exit(1)

    d = json.loads(sb.read_text(encoding="utf-8"))
    s = get_settings()

    sketch_dir = Path("assets/sketch"); sketch_dir.mkdir(parents=True, exist_ok=True)
    peeps_dir = Path("assets/peeps");   peeps_dir.mkdir(parents=True, exist_ok=True)
    undraw_dir = Path("assets/undraw"); undraw_dir.mkdir(parents=True, exist_ok=True)

    counts = {"sketch": 0, "peeps": 0, "undraw": 0}
    failed_scenes = []
    for sc in d["scenes"]:
        sid = sc["scene_id"]
        if s.kadr_sketch and sc.get("sketch"):
            if render_sketch(sc["sketch"], sketch_dir / f"{sid}.png"):
                counts["sketch"] += 1
                sc["render_sketch"] = True
            else:
                sc["render_sketch"] = False
                sc["sketch_failed_reason"] = "mermaid_render_failed"
                failed_scenes.append(sid)
        if s.kadr_peeps:
            for p in sc.get("peeps") or []:
                out = peeps_dir / f'{p["id"]}_{sid}.png'
                if render_peeps(p["seed"], out):
                    counts["peeps"] += 1
        if s.kadr_undraw and sc.get("undraw"):
            if render_undraw(sc["undraw"], undraw_dir / f"{sid}.png"):
                counts["undraw"] += 1

    if failed_scenes:
        print(f"sketch FAILED for: {', '.join(failed_scenes)}")
        print("  причина: см. warning в логе выше (P0.3 sketch render failed)")

    print("готово:", counts)


if __name__ == "__main__":
    main()