"""Fail-closed frame-level Visual QA for rendered KadrFarm scenes.

Statuses are explicit: PASS, FAIL, SKIPPED, ERROR. Only PASS is success.
This module is optional and is imported by Pipeline only when enabled.
"""
from __future__ import annotations

import base64
import json
import re
import subprocess
from pathlib import Path

from ..config import get_settings

PROMPT = """Ты — Visual QA KadrFarm. Тебе переданы narration, key_points и четыре кадра
из разных частей одной сцены. Проверь: смысловое соответствие, читаемость,
обрезку, перекрытия, safe area, дублирующие визуальные представления,
неподтверждённые числовые показатели и соответствие единому стилю.

Стиль sketch_infographic: светлая бумажная поверхность, тёмные контуры,
сдержанные акценты. Mermaid-схема и Open Peeps-персонаж — допустимые части
композиции, если они не закрывают подписи и главные объекты.

Верни только JSON с обязательными полями:
{"pass": true|false,
 "issues": [{"severity":"critical|major|minor", "text":"конкретная проблема"}]}
`pass` обязан быть настоящим JSON boolean. Не добавляй Markdown.
PASS допустим только без critical и при менее чем двух major issues."""


def _frames(mp4: Path, out_dir: Path) -> list[tuple[float, Path]]:
    """Extract four distinct frames or raise; no partial/empty frame set."""
    settings = get_settings()
    probe = subprocess.run(
        [settings.ffprobe_path, "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(mp4)],
        capture_output=True, text=True, check=True,
    )
    duration = float((probe.stdout or "").strip())
    if duration <= 0.8:
        raise RuntimeError(f"scene duration too short for four-frame QA: {duration}")
    timestamps = [duration * fraction for fraction in (0.12, 0.38, 0.64, 0.88)]
    extracted: list[tuple[float, Path]] = []
    out_dir.mkdir(parents=True, exist_ok=True)
    for index, timestamp in enumerate(timestamps):
        jpg = out_dir / f"_visual_qa_{index:02d}.jpg"
        result = subprocess.run(
            [settings.ffmpeg_path, "-y", "-ss", f"{timestamp:.3f}", "-i", str(mp4),
             "-frames:v", "1", "-vf", "scale=1280:-2", "-q:v", "3", str(jpg)],
            capture_output=True, text=True,
        )
        if result.returncode != 0 or not jpg.is_file() or jpg.stat().st_size < 1000:
            detail = (result.stderr or result.stdout or "frame extraction failed")[-1200:]
            raise RuntimeError(f"could not extract QA frame {index}: {detail}")
        extracted.append((timestamp, jpg))
    if len(extracted) != 4:
        raise RuntimeError(f"expected 4 QA frames, got {len(extracted)}")
    return extracted


def _has_undraw(scene_id: str, project_root: Path) -> bool:
    return (project_root / "assets" / "undraw" / f"{scene_id}.png").is_file()


def _parse_vision_result(raw: str) -> dict:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw or "").strip(), flags=re.I | re.M)
    data = json.loads(text)
    if not isinstance(data, dict) or type(data.get("pass")) is not bool:
        raise ValueError("Visual QA response must contain an explicit boolean 'pass'")
    issues = data.get("issues")
    if not isinstance(issues, list):
        raise ValueError("Visual QA response must contain an issues array")
    normalized = []
    for item in issues:
        if not isinstance(item, dict):
            raise ValueError("Visual QA issue must be an object")
        severity = item.get("severity")
        message = item.get("text")
        if severity not in {"critical", "major", "minor"} or not isinstance(message, str) or not message.strip():
            raise ValueError("Visual QA issue must have valid severity and non-empty text")
        normalized.append({"severity": severity, "text": message.strip()[:1000]})
    critical = any(i["severity"] == "critical" for i in normalized)
    major_count = sum(i["severity"] == "major" for i in normalized)
    passed = data["pass"] and not critical and major_count < 2
    return {"status": "PASS" if passed else "FAIL", "pass": passed, "issues": normalized}


def check_scene(scene_dir: Path, sc: dict) -> dict:
    """Evaluate one rendered scene. Anything uncertain is not reported as PASS."""
    settings = get_settings()
    scene_dir = Path(scene_dir).resolve()
    scene_id = scene_dir.name
    mp4 = scene_dir / "render" / f"{scene_id}.mp4"
    if not mp4.is_file() or mp4.stat().st_size == 0:
        return {"scene_id": scene_id, "status": "ERROR", "error": "rendered scene MP4 is missing"}
    if _has_undraw(scene_id, Path(settings.root).resolve()):
        return {
            "scene_id": scene_id, "status": "SKIPPED",
            "reason": "unDraw asset present; this asset must not be sent to a vision model",
        }

    try:
        frames = _frames(mp4, scene_dir)
        content = [{
            "type": "text",
            "text": (
                f"SCENE_ID: {scene_id}\n"
                f"NARRATION: {sc.get('narration', '')}\n"
                f"KEY_POINTS: {json.dumps(sc.get('key_points', []), ensure_ascii=False)}\n"
                f"VISUAL_MODE: {sc.get('visual_mode', '')}\n\n{PROMPT}"
            ),
        }]
        for timestamp, jpg in frames:
            encoded = base64.b64encode(jpg.read_bytes()).decode("ascii")
            content.extend([
                {"type": "text", "text": f"FRAME_AT_SECONDS: {timestamp:.2f}"},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}},
            ])
        from openai import OpenAI
        if not settings.llm_primary_api_key:
            raise RuntimeError("primary LLM API key is not configured")
        if not settings.llm_visual_model:
            raise RuntimeError("LLM_VISUAL_MODEL is not configured; refusing an implicit model choice")
        client = OpenAI(
            base_url=settings.llm_primary_base_url,
            api_key=settings.llm_primary_api_key,
            timeout=180,
        )
        response = client.chat.completions.create(
            model=settings.llm_visual_model,
            messages=[{"role": "user", "content": content}],
        )
        if not response.choices:
            raise RuntimeError("Visual QA provider returned no choices")
        raw = response.choices[0].message.content or ""
        result = _parse_vision_result(raw)
        result["scene_id"] = scene_id
        result["frames_checked"] = len(frames)
        return result
    except Exception as exc:
        return {"scene_id": scene_id, "status": "ERROR", "error": f"{type(exc).__name__}: {exc}"}
