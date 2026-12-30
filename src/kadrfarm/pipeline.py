import math
import json
import logging
import re
import subprocess
import wave as _wave
from pathlib import Path
from .config import Settings, get_settings
from .llm.client import LLMClient
from .llm.schemas import SceneCompositionPlan, Storyboard, TextObject
from .numeric_evidence import contains_quantitative_claim
from .director.global_director import make_storyboard
from .director.scene_director import make_scene_plan, SceneDirectorError
from .tts.kokoro import KokoroTTS
from .render.hyperframes import HyperFramesRenderer
from .render.visual_layout import attach_layout_contract, reflow_comparison_panel_notes
from .render.composition_qa import inspect_composition, resolve_sketch_conflicts
from .render.hybrid_layers import (
    prepare_hybrid_storyboard,
    dedupe_sketch_flow_objects,
    enforce_sketch_composition_budget,
)
from .render.visual_design_qa import inspect_visual_design
from .render.text_fit import fit_text_objects
from .audio.mixer import concat_scenes, mux_audio, pad_wav_to_duration

log = logging.getLogger(__name__)


def _bbox(o) -> tuple[float, float, float, float] | None:
    """Возвращает (x1, y1, x2, y2) для объекта ShapeObject или dict."""
    try:
        if hasattr(o, "x"):
            x, y = float(o.x or 0), float(o.y or 0)
            w, h = float(o.width or 0), float(o.height or 0)
        else:
            x, y = float(o.get("x", 0) or 0), float(o.get("y", 0) or 0)
            w, h = float(o.get("width", 0) or 0), float(o.get("height", 0) or 0)
        return x, y, x + w, y + h
    except (TypeError, ValueError):
        return None


def _overlap_ratio(a, b) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    if ix2 <= ix1 or iy2 <= iy1:
        return 0.0
    inter = (ix2 - ix1) * (iy2 - iy1)
    area_a = max(1.0, (ax2 - ax1) * (ay2 - ay1))
    return inter / area_a


def _apply_peeps_avoidance(plan, peeps: list[dict],
                            frame_w: int = 1920, frame_h: int = 1080) -> None:
    """P0.2: если персонаж Open Peeps перекрывает контент плана —
    двигаем ПЕРСОНАЖА (объекты не трогаем). Если места нет — помечаем
    _skip: True (персонаж не вставляется в эту сцену).

    panel_frame НЕ считается препятствием: это контейнер, персонаж поверх
    рамки — нормальный комикс-приём. Считаем только содержимое.
    """
    if not peeps:
        return

    PEEPS_WIDTH_PCT = 0.14
    peep_px = PEEPS_WIDTH_PCT * frame_w

    # Собираем "жёсткие" bbox — только содержимое, не panel_frame
    hard_boxes: list[tuple[float, float, float, float]] = []
    for shot in plan.shots:
        comp = getattr(shot, "composition", None)
        if comp is None:
            continue
        for o in getattr(comp, "objects", []) or []:
            st = getattr(o, "shape_type", None)
            uk = getattr(o, "ui_kind", None)
            if st in ("arrow", "line", "connector"):
                continue
            if uk in {"panel_frame", "halftone_bg", "speed_lines", "narration_box"}:
                continue  # structural/background/decorative layer, not a blocking obstacle
            b = _bbox(o)
            if b and st == "rect":
                area = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
                if area >= frame_w * frame_h * 0.5:
                    continue
            if b:
                hard_boxes.append(b)

    def overlap(px_norm: float, py_norm: float) -> float:
        cx = px_norm * frame_w
        cy = py_norm * frame_h
        pb = (cx - peep_px / 2, cy - peep_px / 2,
              cx + peep_px / 2, cy + peep_px / 2)
        area = max(1.0, peep_px * peep_px)
        total = 0.0
        for hb in hard_boxes:
            ix1, iy1 = max(pb[0], hb[0]), max(pb[1], hb[1])
            ix2, iy2 = min(pb[2], hb[2]), min(pb[3], hb[3])
            if ix2 <= ix1 or iy2 <= iy1:
                continue
            total += (ix2 - ix1) * (iy2 - iy1) / area
        return total

    def in_frame(px_norm: float, py_norm: float) -> bool:
        cx, cy = px_norm * frame_w, py_norm * frame_h
        in_frame_bounds = (cx - peep_px / 2 >= 0 and cx + peep_px / 2 <= frame_w
                           and cy - peep_px / 2 >= 0 and cy + peep_px / 2 <= frame_h)
        if not in_frame_bounds:
            return False
        if isinstance(guide, dict):
            return (cx - peep_px / 2 >= gx and cx + peep_px / 2 <= gx + gw
                    and cy - peep_px / 2 >= gy and cy + peep_px / 2 <= gy + gh)
        return True

    # Candidate centers stay inside the reserved guide zone when one exists.
    contract = getattr(plan, "layout_contract", None) or {}
    guide = (contract.get("zones") or {}).get("guide")
    if isinstance(guide, dict):
        gx = float(guide.get("x", 0)); gy = float(guide.get("y", 0))
        gw = float(guide.get("width", frame_w)); gh = float(guide.get("height", frame_h))
        xmin, xmax = (gx + peep_px / 2) / frame_w, (gx + gw - peep_px / 2) / frame_w
        ymin, ymax = (gy + peep_px / 2) / frame_h, (gy + gh - peep_px / 2) / frame_h
        midx, midy = (xmin + xmax) / 2, (ymin + ymax) / 2
        candidates = [
            (midx, midy), (xmin, ymin), (xmax, ymin),
            (xmin, ymax), (xmax, ymax),
            (midx, ymin), (midx, ymax),
        ]
    else:
        candidates = [
            (0.82, 0.60), (0.82, 0.75), (0.18, 0.60), (0.18, 0.75),
            (0.82, 0.25), (0.18, 0.25), (0.50, 0.75), (0.50, 0.25),
            (0.92, 0.60), (0.92, 0.75), (0.92, 0.25),
            (0.08, 0.60), (0.08, 0.75), (0.08, 0.25),
        ]

    for p in peeps:
        try:
            px = float(p.get("x", 0.5))
            py = float(p.get("y", 0.5))
        except (TypeError, ValueError):
            continue

        cur = overlap(px, py)
        if cur <= 0.10:
            continue  # уже свободно — ничего не трогаем

        best_pos = None
        best_ov = cur
        for cx, cy in candidates:
            if not in_frame(cx, cy):
                continue
            ov = overlap(cx, cy)
            if ov < best_ov:
                best_ov = ov
                best_pos = (cx, cy)

        if best_pos is not None and best_ov < 0.20:
            p["x"], p["y"] = best_pos
            log.info(
                "P0.2: peep %s moved (%.2f,%.2f) -> (%.2f,%.2f), "
                "overlap %.0f%% -> %.0f%%",
                p.get("id", "?"), px, py, best_pos[0], best_pos[1],
                cur * 100, best_ov * 100,
            )
        elif best_pos is not None and best_ov < cur - 0.15:
            # единственное доступное место всё равно плохое — но лучше
            p["x"], p["y"] = best_pos
            log.warning(
                "P0.2: peep %s moved (%.2f,%.2f) -> (%.2f,%.2f), "
                "overlap %.0f%% -> %.0f%% (still >20%%)",
                p.get("id", "?"), px, py, best_pos[0], best_pos[1],
                cur * 100, best_ov * 100,
            )
        else:
            p["_skip"] = True
            p["_skip_reason"] = f"no room, best overlap {best_ov*100:.0f}%"
            log.warning(
                "P0.2: peep %s SKIPPED — no free position, "
                "best overlap %.0f%% (was %.0f%%)",
                p.get("id", "?"), best_ov * 100, cur * 100,
            )

def _strip_fabricated_plan(plan, allowed_source_refs: set[str] | None = None) -> int:
    """Clear unsupported quantitative UI values on both fresh and cached plans.

    Absence of evidence means None/empty data, never a fabricated 0.0.
    Visible text and narration are not silently rewritten; the numeric QA report
    below marks missing claim-level references and strict mode can stop the run.
    """
    allowed = set(allowed_source_refs or ())
    stripped = 0
    quantitative_kinds = {"gauge", "progress", "stat_card", "chart_bars", "chart_line"}
    for shot in plan.shots:
        comp = getattr(shot, "composition", None)
        if comp is None:
            continue
        for obj in getattr(comp, "objects", []) or []:
            if getattr(obj, "shape_type", None) != "ui":
                continue
            if getattr(obj, "ui_kind", None) not in quantitative_kinds:
                continue
            source_ref = str(getattr(obj, "value_source_ref", "") or "")
            if source_ref and source_ref in allowed:
                continue
            changed = False
            if getattr(obj, "value", None) is not None:
                obj.value = None
                changed = True
            if getattr(obj, "values", None) is not None:
                obj.values = None
                changed = True
            for attr in ("label", "subtitle"):
                value = getattr(obj, attr, None)
                if value and contains_quantitative_claim(value):
                    setattr(obj, attr, None)
                    changed = True
            if changed:
                stripped += 1
                log.warning(
                    "Removed unsupported numeric UI data: scene=%s shot=%s object=%s",
                    getattr(plan, "scene_id", "?"), getattr(shot, "shot_id", "?"),
                    getattr(obj, "object_id", "?"),
                )
    return stripped


def _numeric_claim_issues(plan, allowed_source_refs: set[str] | None = None) -> list[str]:
    """Return visible numeric claims without claim-level evidence references."""
    allowed = set(allowed_source_refs or ())
    issues: list[str] = []
    for shot in plan.shots:
        narration = str(getattr(shot, "narration_text", "") or "")
        narration_refs = set(getattr(shot, "narration_source_refs", []) or [])
        if contains_quantitative_claim(narration) and not (narration_refs & allowed):
            issues.append(f"{shot.shot_id}: narration has digits but no allowed narration_source_refs")
        for obj in shot.composition.objects:
            if getattr(obj, "kind", None) != "text":
                continue
            content = getattr(obj, "content", None)
            text = str(getattr(content, "text", "") or "")
            refs = set(getattr(content, "source_refs", []) or [])
            text_ref = getattr(content, "text_source_ref", None)
            if text_ref:
                refs.add(str(text_ref))
            if contains_quantitative_claim(text):
                if not (refs & allowed):
                    issues.append(f"{shot.shot_id}/{obj.object_id}: numeric text has no allowed source_refs")
                elif refs - allowed:
                    issues.append(f"{shot.shot_id}/{obj.object_id}: numeric text cites undeclared source_refs")
    return issues


def _atomic_write_json(path: Path, data) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _wav_duration_ms(path: Path) -> int:
    with _wave.open(str(path), "rb") as w:
        return int(round(w.getnframes() / w.getframerate() * 1000))


def _shot_narration(shot) -> str:
    if shot.narration_text and shot.narration_text.strip():
        return shot.narration_text.strip()
    captions = [o.content.text for o in shot.composition.objects
                if isinstance(o, TextObject) and o.role in ("caption", "badge") and o.content.text.strip()]
    if captions:
        return " ".join(captions).strip()
    texts = [o.content.text for o in shot.composition.objects
             if isinstance(o, TextObject) and o.role not in ("label", "headline", "title") and o.content.text.strip()]
    return " ".join(texts).strip() or shot.shot_id


class Pipeline:
    def __init__(self, settings: Settings | None = None):
        self.s = settings or get_settings()
        self.llm = LLMClient(self.s)
        self.tts = KokoroTTS(self.s)
        self.renderer = HyperFramesRenderer(self.s)

    def _critic_retries(self) -> int:
        """P1a: сколько retry при низком score Critic.
        Critic всегда через primary MWS (creative_json, no fallback).
        'secondary' — артефакт старой конфигурации → warning + primary.
        """
        provider = (self.s.director_critic_provider or "primary").strip().lower()
        if provider == "none":
            return 0
        if provider == "secondary":
            log.warning(
                "P1a: director_critic_provider='secondary' is deprecated — "
                "critic uses primary MWS only (creative_json). "
                "Treating as 'primary'. Set 'none' to disable."
            )
            return 1
        return 1  # primary (default)

    def run(self, topic: str, run_dir: Path, target_scenes: int | None = None,
            storyboard_path: Path | None = None, video_id: str | None = None) -> Path:
        import re as _re
        run_dir.mkdir(parents=True, exist_ok=True)
        state_path = run_dir / "run.json"

        # P0: записать run в БД истории (не критично — при ошибке продолжаем)
        run_id: int | None = None
        try:
            from .history.db import HistoryDB
            _db = HistoryDB(self.s.db_path)
            if state_path.exists():
                try:
                    _existing = json.loads(state_path.read_text(encoding="utf-8"))
                    run_id = _existing.get("run_id")
                except Exception:
                    run_id = None
            if run_id is None:
                run_id = _db.create_run(str(run_dir), video_id, topic or "")
        except Exception as _exc:
            log.warning("create_run failed: %s (continuing)", _exc)

        if video_id is None and storyboard_path:
            try:
                maybe = storyboard_path.parent.name
                if maybe and maybe != "scripts" and _re.fullmatch(r"[A-Za-z0-9_-]{11}", maybe):
                    video_id = maybe
            except Exception:
                pass

        if state_path.exists():
            state = json.loads(state_path.read_text(encoding="utf-8"))
            storyboard = Storyboard.model_validate(state["storyboard"])
            if video_id and "video_id" not in state:
                state["video_id"] = video_id
                _atomic_write_json(state_path, state)
        elif storyboard_path and storyboard_path.is_file():
            storyboard = Storyboard.model_validate(
                json.loads(storyboard_path.read_text(encoding="utf-8"))
            )
            state = {"storyboard": storyboard.model_dump(mode="json"), "scenes": {}}
            if video_id:
                state["video_id"] = video_id
            _atomic_write_json(state_path, state)
            log.info("storyboard loaded from %s", storyboard_path)
        else:
            storyboard = make_storyboard(self.llm, topic, target_scenes)
            state = {"storyboard": storyboard.model_dump(mode="json"), "scenes": {}}
            if video_id:
                state["video_id"] = video_id
            _atomic_write_json(state_path, state)
        if run_id is not None and "run_id" not in state:
            state["run_id"] = run_id
            _atomic_write_json(state_path, state)

        # Hybrid assets are prepared before Scene Director/Critic. Their prompts
        # must describe only layers that will actually be present in the render.
        planning_storyboard = prepare_hybrid_storyboard(storyboard, self.s)
        planning_scenes = {scene.scene_id: scene for scene in planning_storyboard.scenes}

        completed: list[SceneCompositionPlan] = []
        plans: list[SceneCompositionPlan] = []
        for idx, scene in enumerate(planning_storyboard.scenes):
            if scene.scene_id in state["scenes"] and state["scenes"][scene.scene_id].get("status") == "ok":
                plan = SceneCompositionPlan.model_validate(state["scenes"][scene.scene_id]["plan"])
                plans.append(plan); completed.append(plan); continue
            try:
                plan = make_scene_plan(
                    self.llm, planning_storyboard, idx, completed,
                    max_critic_retries=self._critic_retries(),
                    dump_dir=run_dir / "recovery" / "scene_director",
                )
            except SceneDirectorError as exc:
                state["scenes"][scene.scene_id] = {"status": "rejected", "error": str(exc)}
                _atomic_write_json(state_path, state)
                raise
            state["scenes"][scene.scene_id] = {"status": "ok", "plan": plan.model_dump(mode="json")}
            _atomic_write_json(state_path, state)
            plans.append(plan); completed.append(plan)

        scene_mp4s: list[Path] = []
        voice_parts: list[Path] = []
        frame_ms = 1000.0 / self.s.video_fps
        geometry_reports = []
        design_reports = []
        visual_reports = []

        for plan in plans:
            active_scene = planning_scenes.get(plan.scene_id)
            allowed_refs = set(getattr(active_scene, "source_refs", []) or []) if active_scene else set()

            # Re-check cached plans as well as fresh ones; never replace an
            # unsupported number with zero because zero is also a factual value.
            n_stripped = _strip_fabricated_plan(plan, allowed_refs)
            if n_stripped > 0:
                log.info("%s — removed %d unsupported numeric UI values", plan.scene_id, n_stripped)
            numeric_issues = _numeric_claim_issues(plan, allowed_refs)
            if numeric_issues:
                log.warning("%s — numeric claims need source references: %s",
                            plan.scene_id, "; ".join(numeric_issues))
                if int(getattr(self.s, "kadr_numeric_strict", 1) or 0) == 1:
                    raise RuntimeError(
                        f"Numeric evidence gate failed for {plan.scene_id}: "
                        + "; ".join(numeric_issues)
                        + ". Add claim-level source references or regenerate this scene."
                    )

            plan.style_bible = storyboard.style_bible
            if active_scene is not None:
                attach_layout_contract(
                    plan, active_scene,
                    sketch_active=bool(active_scene.sketch),
                    peeps_active=bool(active_scene.peeps),
                )
                dedupe_sketch_flow_objects(plan, active_scene)
                removed_overlays = enforce_sketch_composition_budget(plan, active_scene)
                if removed_overlays:
                    log.info("%s — FLOW sketch guard removed %d competing objects",
                             plan.scene_id, removed_overlays)
                panel_repairs = reflow_comparison_panel_notes(plan)
                if panel_repairs:
                    log.info("%s — comparison panel notes reflowed: %s",
                             plan.scene_id,
                             ", ".join(r["object_id"] for r in panel_repairs))
                plan.peeps = [dict(p) for p in (active_scene.peeps or [])]
                _apply_peeps_avoidance(plan, plan.peeps)
                conflicts = resolve_sketch_conflicts(plan)
                if conflicts:
                    log.info("%s — Mermaid layer suppressed due to native overlap: %s",
                             plan.scene_id, ", ".join(conflicts))

            # Fit one-line text against its real object width before QA and HTML
            # generation. The browser renderer repeats a glyph-metric check.
            text_fit_report = fit_text_objects(plan)
            if text_fit_report["repairs"]:
                log.info("%s — text fit adjusted %d object(s): %s",
                         plan.scene_id, len(text_fit_report["repairs"]),
                         ", ".join(
                             f"{item['object_id']} {item['from_font_size']}→{item['to_font_size']}px"
                             for item in text_fit_report["repairs"]
                         ))
            if text_fit_report["unresolved"]:
                log.warning("%s — %d text object(s) still exceed their safe width",
                            plan.scene_id, len(text_fit_report["unresolved"]))

            if int(getattr(self.s, "kadr_design_qa", 1) or 0) == 1:
                design_report = inspect_visual_design(plan, active_scene)
                design_report["text_fit"] = text_fit_report
                design_reports.append(design_report)
                _atomic_write_json(run_dir / "design_qa.json", design_reports)
                if design_report["status"] != "PASS":
                    log.warning(
                        "Visual Design QA %s: %s (%d issue(s))",
                        plan.scene_id, design_report["status"],
                        design_report["issue_count"],
                    )
                if int(getattr(self.s, "kadr_design_strict", 0) or 0) == 1:
                    if design_report["status"] != "PASS":
                        raise RuntimeError(
                            f"Visual Design QA strict gate failed for {plan.scene_id}; "
                            "see design_qa.json. No final video was assembled."
                        )

            if int(getattr(self.s, "kadr_geometry_qa", 1) or 0) == 1:
                report = inspect_composition(plan, peeps=plan.peeps or [])
                report["numeric_claim_issues"] = list(numeric_issues)
                geometry_reports.append(report)
                if report["status"] != "PASS" or numeric_issues:
                    log.warning("Geometry QA %s: %s issue(s), numeric=%d",
                                plan.scene_id, report["issue_count"], len(numeric_issues))
                if int(getattr(self.s, "kadr_geometry_strict", 0) or 0) == 1:
                    if report["status"] != "PASS" or numeric_issues:
                        _atomic_write_json(run_dir / "geometry_qa.json", geometry_reports)
                        raise RuntimeError(
                            f"Geometry QA strict gate failed for {plan.scene_id}; "
                            "see geometry_qa.json. No final video was assembled."
                        )

            # Сохраняем план с layout/style и фактическими гибридными слоями.
            if plan.scene_id in state["scenes"]:
                state["scenes"][plan.scene_id]["plan"] = plan.model_dump(mode="json")
                _atomic_write_json(state_path, state)
            if geometry_reports:
                _atomic_write_json(run_dir / "geometry_qa.json", geometry_reports)

            sdir = run_dir / "scenes" / plan.scene_id
            sdir.mkdir(parents=True, exist_ok=True)
            wavs: list[Path] = []
            for shot in plan.shots:
                text = _shot_narration(shot)
                wav = sdir / f"{shot.shot_id}.wav"
                if not wav.exists():
                    self.tts.synthesize(text, wav)
                audio_ms = _wav_duration_ms(wav)
                raw_dur = audio_ms + 300
                new_duration = int(((raw_dur + frame_ms - 1) // frame_ms) * frame_ms)

                # === P0.1: rescale events + anchors под фактическую длительность ===
                old_duration = shot.duration_ms or 0
                if old_duration > 0 and new_duration > 0 and old_duration != new_duration:
                    ratio = new_duration / old_duration
                    n_ev = 0
                    for ev in shot.events:
                        ev.start_ms = int(ev.start_ms * ratio)
                        ev.duration_ms = max(50, int(ev.duration_ms * ratio))
                        if ev.start_ms + ev.duration_ms > new_duration:
                            ev.duration_ms = max(50, new_duration - ev.start_ms)
                        n_ev += 1
                    for anchor in shot.speech_anchors:
                        anchor.start_ms = int(anchor.start_ms * ratio)
                        anchor.end_ms = int(anchor.end_ms * ratio)
                    log.info(
                        "P0.1: shot %s rescale %d→%d ms (ratio %.2f), "
                        "%d events + %d anchors rescaled",
                        shot.shot_id, old_duration, new_duration, ratio,
                        n_ev, len(shot.speech_anchors),
                    )
                shot.duration_ms = new_duration

                padded = sdir / f"{shot.shot_id}_padded.wav"
                pad_wav_to_duration(wav, shot.duration_ms, padded, self.s)
                wavs.append(padded)

            # === P0.1: persist updated plan (actual durations + rescaled events) ===
            if plan.scene_id in state["scenes"]:
                state["scenes"][plan.scene_id]["plan"] = plan.model_dump(mode="json")
                _atomic_write_json(state_path, state)

            mp4 = self.renderer.render_scene(plan, sdir / "render")
            if int(getattr(self.s, "kadr_visual_qa", 0) or 0) == 1:
                from .director.visual_qa import check_scene
                qa_scene = active_scene.model_dump(mode="json") if active_scene is not None else {}
                qa_result = check_scene(sdir, qa_scene)
                visual_reports.append(qa_result)
                _atomic_write_json(run_dir / "visual_qa.json", visual_reports)
                if qa_result.get("status") != "PASS":
                    raise RuntimeError(
                        f"Visual QA {plan.scene_id}: {qa_result.get('status')}; "
                        "video finalization stopped. See visual_qa.json."
                    )

            scene_mp4s.append(mp4)
            voice_parts.extend(wavs)

        silent_mp4 = run_dir / "silent.mp4"
        concat_scenes(scene_mp4s, silent_mp4)

        voice_list = run_dir / "voice_concat.txt"
        voice_list.write_text("\n".join(f"file '{p.resolve().as_posix()}'" for p in voice_parts), encoding="utf-8")
        voice_wav = run_dir / "voice.wav"
        subprocess.run([self.s.ffmpeg_path, "-y", "-f", "concat", "-safe", "0",
                        "-i", str(voice_list), "-c:a", "pcm_s16le", str(voice_wav)], check=True)

        final_mp4 = run_dir / "final.mp4"
        mux_audio(silent_mp4, voice_wav, final_mp4, self.s)
        return final_mp4