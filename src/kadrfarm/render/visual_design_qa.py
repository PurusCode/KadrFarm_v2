"""Deterministic visual-design contract checks (no provider calls required)."""
from __future__ import annotations

from typing import Any
import math
from .text_fit import available_width_for_role, estimate_single_line_width, iter_fit_candidates

FRAME_W = 1920.0
FRAME_H = 1080.0


def _get(value: Any, name: str, default=None):
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def _rect(obj: Any):
    try:
        x = float(_get(obj, "x", 0) or 0)
        y = float(_get(obj, "y", 0) or 0)
        w = float(_get(obj, "width", 0) or 0)
        h = float(_get(obj, "height", 0) or 0)
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in (x, y, w, h)) or w <= 0 or h <= 0:
        return None
    return (x, y, x + w, y + h)


def _area(rect) -> float:
    return max(0.0, rect[2] - rect[0]) * max(0.0, rect[3] - rect[1])


def _intersection(a, b) -> float:
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(
        0.0, min(a[3], b[3]) - max(a[1], b[1])
    )


def _zone_rect(zone: Any):
    try:
        x, y = float(_get(zone, "x")), float(_get(zone, "y"))
        w, h = float(_get(zone, "width")), float(_get(zone, "height"))
        if w <= 0 or h <= 0:
            return None
        return (x, y, x + w, y + h)
    except (TypeError, ValueError):
        return None


def _text(obj: Any) -> str:
    content = _get(obj, "content", {}) or {}
    return str(_get(content, "text", "") or "").strip()


def _issue(code: str, severity: str, message: str, object_ids: list[str] | None = None):
    return {
        "code": code, "severity": severity, "message": message,
        "object_ids": object_ids or [],
    }


def _number(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    return result if math.isfinite(result) else default


def inspect_visual_design(plan: Any, scene: Any = None) -> dict:
    """Validate scene-level composition intent before TTS/render.

    This is a deterministic contract QA, not a substitute for inspecting
    rendered pixels. Pixel-level vision QA remains a separate opt-in stage.
    """
    scene_id = str(_get(plan, "scene_id", "?"))
    mode = str(_get(plan, "visual_mode", "") or _get(scene, "visual_mode", "hero") or "hero").lower()
    contract = _get(plan, "layout_contract", {}) or {}
    frame = _get(contract, "frame", {}) or {}
    try:
        frame_w = float(_get(frame, "width", FRAME_W) or FRAME_W)
        frame_h = float(_get(frame, "height", FRAME_H) or FRAME_H)
    except (TypeError, ValueError):
        frame_w, frame_h = FRAME_W, FRAME_H
    zones = _get(contract, "zones", {}) or {}
    main_zone = _zone_rect(_get(zones, "main_visual", {}))
    sketch_spec = _get(scene, "sketch", None) or {}
    sketch_active = (
        str(_get(sketch_spec, "layout", "")).lower() == "flow"
        and _get(plan, "render_sketch", None) is not False
    )

    issues: list[dict] = []
    all_objects = []
    for shot in (_get(plan, "shots", []) or []):
        for obj in (_get(_get(shot, "composition", {}), "objects", []) or []):
            all_objects.append((shot, obj))

    headlines = [obj for _, obj in all_objects
                 if _get(obj, "kind") == "text"
                 and _get(obj, "role") in {"headline", "title"}
                 and _text(obj)]
    captions = [obj for _, obj in all_objects
                if _get(obj, "kind") == "text"
                and _get(obj, "role") == "caption"
                and _text(obj)]
    if not headlines:
        issues.append(_issue("missing_headline", "major",
                             "Scene has no visible headline text object."))
    else:
        small = [str(_get(obj, "object_id", "?")) for obj in headlines
                 if _number(_get(obj, "font_size", 0)) < 40]
        if small:
            issues.append(_issue("headline_too_small", "major",
                                 "Headline font is below the 40 px design minimum.", small))
    if not captions:
        issues.append(_issue("missing_caption", "major",
                             "Scene has no narration/caption text object."))
    else:
        small = [str(_get(obj, "object_id", "?")) for obj in captions
                 if _number(_get(obj, "font_size", 0)) < 22]
        if small:
            issues.append(_issue("caption_too_small", "minor",
                                 "Caption font is below the 22 px readability floor.", small))

    text_overflow = []
    for obj, role, value in iter_fit_candidates(plan):
        width = _number(_get(obj, "width", 0))
        font_size = _number(_get(obj, "font_size", 0))
        if width <= 0 or font_size <= 0:
            continue
        estimated = estimate_single_line_width(value, font_size, role)
        available = available_width_for_role(width, role)
        if estimated > available * 1.01:
            text_overflow.append(str(_get(obj, "object_id", "?")))
    if text_overflow:
        issues.append(_issue(
            "text_width_overflow", "major",
            "One-line text is estimated to exceed its rendered box; reduce font size or widen the object.",
            text_overflow,
        ))

    visual_objects = [(shot, obj, _rect(obj)) for shot, obj in all_objects
                      if _get(obj, "kind") != "text" and _rect(obj) is not None
                      and _get(obj, "shape_type") not in {"arrow", "line", "connector"}]

    if mode == "flow" and sketch_active:
        sketch_zone = _zone_rect(_get(zones, "sketch", _get(zones, "main_visual", {})))
        if sketch_zone is None:
            issues.append(_issue("missing_sketch_zone", "critical",
                                 "FLOW sketch is enabled but no valid sketch zone is reserved."))
        else:
            zone_width = sketch_zone[2] - sketch_zone[0]
            zone_height = sketch_zone[3] - sketch_zone[1]
            if zone_width < frame_w * 0.65 or zone_height < frame_h * 0.30:
                issues.append(_issue(
                    "sketch_zone_too_small", "major",
                    "FLOW sketch area is too small to be the scene's primary visual "
                    f"({zone_width:.0f}x{zone_height:.0f} px).",
                ))
            intruders = []
            for _, obj in all_objects:
                rect = _rect(obj)
                if rect is None:
                    continue
                role = _get(obj, "role")
                if _get(obj, "kind") == "text" and role in {"headline", "title", "caption"}:
                    continue
                ratio = _intersection(rect, sketch_zone) / max(1.0, _area(rect))
                if ratio >= 0.08:
                    intruders.append(str(_get(obj, "object_id", "?")))
            if intruders:
                issues.append(_issue(
                    "sketch_zone_overlays", "major",
                    "Native foreground objects compete with the Mermaid FLOW diagram.",
                    intruders,
                ))
    elif mode == "comparison":
        panels = [(obj, _rect(obj)) for _, obj in all_objects
                  if _get(obj, "kind") == "shape" and _get(obj, "ui_kind") == "panel_frame"
                  and _rect(obj) is not None]
        if len(panels) < 2:
            issues.append(_issue("comparison_panels_missing", "critical",
                                 "Comparison scene needs at least two panel frames."))
        else:
            empty = []
            for panel, panel_rect in panels[:2]:
                children = []
                for _, obj in all_objects:
                    if obj is panel:
                        continue
                    rect = _rect(obj)
                    if rect is None:
                        continue
                    cx, cy = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
                    if panel_rect[0] <= cx <= panel_rect[2] and panel_rect[1] <= cy <= panel_rect[3]:
                        children.append(obj)
                if not children:
                    empty.append(str(_get(panel, "object_id", "?")))
            if empty:
                issues.append(_issue(
                    "comparison_panel_empty", "major",
                    "One or more comparison panels have no visual content.", empty,
                ))
    else:
        if main_zone is None:
            issues.append(_issue("missing_main_visual_zone", "major",
                                 "Scene layout contract has no main_visual zone."))
        else:
            occupancy = 0.0
            for _, _, rect in visual_objects:
                occupancy = max(occupancy, _intersection(rect, main_zone) / max(1.0, _area(main_zone)))
            if occupancy < 0.10:
                issues.append(_issue(
                    "main_visual_underweight", "major",
                    "No substantial visual object occupies the main_visual area "
                    f"(largest intersection is {occupancy:.0%} of the zone).",
                ))

    visual_count = len(visual_objects)
    if sketch_active and visual_count > 8:
        issues.append(_issue(
            "sketch_scene_overloaded", "major",
            f"FLOW sketch scene still has {visual_count} foreground visual objects; "
            "keep the diagram dominant and limit supporting visuals.",
        ))

    critical = any(item["severity"] == "critical" for item in issues)
    status = "FAIL" if critical else ("WARN" if issues else "PASS")
    return {
        "scene_id": scene_id,
        "visual_mode": mode,
        "status": status,
        "issue_count": len(issues),
        "issues": issues,
        "scope": "deterministic plan-level design contract; rendered-pixel QA is separate",
    }
