"""Deterministic geometry QA for native and hybrid scene composition."""
from __future__ import annotations

import math
from typing import Any

FRAME_W = 1920
FRAME_H = 1080
CONTAINER_KINDS = {
    "phone", "laptop", "watch", "card", "panel_frame", "browser_window",
    "video_editor", "desktop_screen", "narration_box", "speech_balloon",
}
DECORATIVE_KINDS = {"halftone_bg", "speed_lines", "sound_bubble", "sfx_burst"}


def _get(obj: Any, name: str, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _rect(obj: Any):
    kind = _get(obj, "shape_type")
    if kind in {"arrow", "line", "connector"}:
        return None
    try:
        x = float(_get(obj, "x", 0) or 0)
        y = float(_get(obj, "y", 0) or 0)
        w = float(_get(obj, "width", 0) or 0)
        h = float(_get(obj, "height", 0) or 0)
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in (x, y, w, h)) or w <= 0 or h <= 0:
        return None
    return x, y, x + w, y + h


def _area(rect) -> float:
    return max(0.0, rect[2] - rect[0]) * max(0.0, rect[3] - rect[1])


def _intersection(a, b) -> float:
    w = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    h = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    return w * h


def _inside(child, parent, margin: float = 2.0) -> bool:
    return (
        child[0] >= parent[0] - margin and child[1] >= parent[1] - margin
        and child[2] <= parent[2] + margin and child[3] <= parent[3] + margin
    )


def _object_name(obj: Any) -> str:
    return str(_get(obj, "object_id", "?"))


def _text(obj: Any) -> bool:
    return _get(obj, "kind") == "text"


def _container(obj: Any) -> bool:
    return _get(obj, "ui_kind") in CONTAINER_KINDS


def _primitive_backplate_ids(boxes: list[tuple[Any, tuple[float, float, float, float]]]) -> set[str]:
    """Infer decorative primitive rectangles used as backgrounds for groups.

    This is intentionally conservative: only a filled primitive rect that is
    drawn before at least two fully-contained objects and has a substantial
    area is treated as a backplate. Child-to-child overlap checks remain active.
    """
    result: set[str] = set()
    for parent_index, (parent, parent_rect) in enumerate(boxes):
        if _get(parent, "kind") != "primitive" or _get(parent, "primitive_type") != "rect":
            continue
        if _area(parent_rect) < 40_000:
            continue
        fill = str(_get(parent, "fill", "") or "").strip().lower()
        if fill in {"", "none", "transparent"}:
            continue
        children = 0
        for child_index, (child, child_rect) in enumerate(boxes):
            if child_index <= parent_index:
                continue
            if child is parent:
                continue
            if _inside(child_rect, parent_rect):
                children += 1
        if children >= 2:
            result.add(_object_name(parent))
    return result


def _issue(code: str, severity: str, message: str, scene_id: str, shot_id: str,
           object_ids: list[str] | None = None) -> dict:
    return {
        "code": code, "severity": severity, "scene_id": scene_id,
        "shot_id": shot_id, "object_ids": object_ids or [], "message": message,
    }


def _zone_rect(zone: dict):
    try:
        x, y = float(zone["x"]), float(zone["y"])
        w, h = float(zone["width"]), float(zone["height"])
        return (x, y, x + w, y + h)
    except (KeyError, TypeError, ValueError):
        return None


def resolve_sketch_conflicts(plan: Any, *, threshold: float = 0.22) -> list[dict]:
    """Suppress a Mermaid overlay when native content occupies its reserved area.

    This is a conservative fallback: keep the richer native composition rather
    than painting an independent diagram over it.
    """
    if getattr(plan, "render_sketch", None) is False:
        return []
    contract = getattr(plan, "layout_contract", None) or {}
    zone = _zone_rect((contract.get("zones") or {}).get("sketch", {}))
    if zone is None:
        return []
    conflicts = []
    for shot in getattr(plan, "shots", []) or []:
        for obj in getattr(getattr(shot, "composition", None), "objects", []) or []:
            if _text(obj):
                continue
            ui_kind = _get(obj, "ui_kind")
            if ui_kind in DECORATIVE_KINDS:
                continue
            own = _rect(obj)
            if own is None:
                continue
            ratio = _intersection(own, zone) / max(1.0, _area(own))
            # Skip tiny primitives used as dots/markers; substantial UI or
            # graphics in the diagram field compete with the Mermaid layer.
            # Small supplementary icons/checkmarks may sit near the diagram
            # without competing with it. Suppress only when a substantial
            # native visual actually occupies the Mermaid field.
            if ratio >= threshold and _area(own) >= 18_000:
                conflicts.append(_object_name(obj))
    if conflicts:
        plan.render_sketch = False
        note = (
            "Layout planner suppressed the Mermaid overlay because native objects "
            "occupy the reserved diagram zone: " + ", ".join(sorted(set(conflicts)))
        )
        plan.notes = f"{plan.notes} {note}".strip() if getattr(plan, "notes", None) else note
    return conflicts


def inspect_composition(plan: Any, *, peeps: list[dict] | None = None,
                        frame_w: int = FRAME_W, frame_h: int = FRAME_H) -> dict:
    """Return PASS/WARN/FAIL and structured issues for a scene plan."""
    issues: list[dict] = []
    scene_id = str(getattr(plan, "scene_id", "?"))
    for shot in getattr(plan, "shots", []) or []:
        shot_id = str(getattr(shot, "shot_id", "?"))
        objects = list(getattr(getattr(shot, "composition", None), "objects", []) or [])
        boxes = []
        for obj in objects:
            rect = _rect(obj)
            if rect is None:
                if _get(obj, "kind") == "text":
                    issues.append(_issue(
                        "invalid_text_bbox", "critical",
                        f"Text object {_object_name(obj)} has non-positive or invalid bounds.",
                        scene_id, shot_id, [_object_name(obj)],
                    ))
                continue
            boxes.append((obj, rect))
            if rect[0] < 0 or rect[1] < 0 or rect[2] > frame_w or rect[3] > frame_h:
                issues.append(_issue(
                    "out_of_frame", "critical",
                    f"Object {_object_name(obj)} is outside the {frame_w}x{frame_h} frame.",
                    scene_id, shot_id, [_object_name(obj)],
                ))

        backplate_ids = _primitive_backplate_ids(boxes)
        texts = [(o, r) for o, r in boxes if _text(o)]
        for i, (a, ra) in enumerate(texts):
            for b, rb in texts[i + 1:]:
                ratio = _intersection(ra, rb) / max(1.0, min(_area(ra), _area(rb)))
                if ratio >= 0.18:
                    issues.append(_issue(
                        "text_text_overlap", "major",
                        f"Text objects {_object_name(a)} and {_object_name(b)} overlap by {ratio:.0%}.",
                        scene_id, shot_id, [_object_name(a), _object_name(b)],
                    ))

        shapes = [(o, r) for o, r in boxes if not _text(o)]
        for i, (a, ra) in enumerate(shapes):
            if _get(a, "ui_kind") in DECORATIVE_KINDS:
                continue
            for b, rb in shapes[i + 1:]:
                if _get(b, "ui_kind") in DECORATIVE_KINDS:
                    continue
                overlap = _intersection(ra, rb)
                if overlap <= 0:
                    continue
                # A child element fully inside a known UI container or an
                # inferred primitive backplate is intended.
                if ((_container(a) and _inside(rb, ra))
                        or (_container(b) and _inside(ra, rb))
                        or (_object_name(a) in backplate_ids and _inside(rb, ra))
                        or (_object_name(b) in backplate_ids and _inside(ra, rb))):
                    continue
                ratio = overlap / max(1.0, min(_area(ra), _area(rb)))
                if ratio >= 0.35 and min(_area(ra), _area(rb)) >= 12_000:
                    issues.append(_issue(
                        "shape_shape_overlap", "major",
                        f"Visual objects {_object_name(a)} and {_object_name(b)} overlap by {ratio:.0%}.",
                        scene_id, shot_id, [_object_name(a), _object_name(b)],
                    ))

        for text_obj, text_rect in texts:
            for shape_obj, shape_rect in shapes:
                overlap = _intersection(text_rect, shape_rect)
                if overlap <= 0:
                    continue
                if ((_container(shape_obj) or _object_name(shape_obj) in backplate_ids)
                        and _inside(text_rect, shape_rect)):
                    continue
                ratio = overlap / max(1.0, _area(text_rect))
                if ratio >= 0.35:
                    issues.append(_issue(
                        "text_shape_overlap", "major",
                        f"Text object {_object_name(text_obj)} is covered by {_object_name(shape_obj)} ({ratio:.0%}).",
                        scene_id, shot_id, [_object_name(text_obj), _object_name(shape_obj)],
                    ))

    # Open Peeps is a square 14%-of-frame-width raster layer in the current renderer.
    for peep in peeps or getattr(plan, "peeps", None) or []:
        if peep.get("_skip"):
            continue
        try:
            cx = float(peep.get("x", 0.5)) * frame_w
            cy = float(peep.get("y", 0.5)) * frame_h
        except (TypeError, ValueError):
            issues.append(_issue("invalid_peep_position", "critical",
                                 "Character has an invalid position.", scene_id, "*",
                                 [str(peep.get("id", "peep"))]))
            continue
        size = frame_w * 0.14
        rect = (cx - size / 2, cy - size / 2, cx + size / 2, cy + size / 2)
        if rect[0] < 0 or rect[1] < 0 or rect[2] > frame_w or rect[3] > frame_h:
            issues.append(_issue("peep_out_of_frame", "major",
                                 "Character raster layer exceeds the frame.", scene_id, "*",
                                 [str(peep.get("id", "peep"))]))
        for shot in getattr(plan, "shots", []) or []:
            for obj in getattr(getattr(shot, "composition", None), "objects", []) or []:
                own = _rect(obj)
                if own is None:
                    continue
                if _text(obj):
                    ratio = _intersection(rect, own) / max(1.0, _area(own))
                    if ratio >= 0.12:
                        issues.append(_issue(
                            "peep_text_overlap", "major",
                            f"Character layer overlaps text {_object_name(obj)} by {ratio:.0%}.",
                            scene_id, str(getattr(shot, "shot_id", "?")),
                            [str(peep.get("id", "peep")), _object_name(obj)],
                        ))
                    continue

                ui_kind = _get(obj, "ui_kind")
                if ui_kind in DECORATIVE_KINDS:
                    continue
                if _get(obj, "shape_type") in {"arrow", "line", "connector"}:
                    continue
                # A large background/frame that fully contains the character
                # is a stage, not a blocking foreground object.
                if _container(obj) and _inside(rect, own):
                    continue
                overlap_ratio = _intersection(rect, own) / max(1.0, _area(rect))
                if overlap_ratio >= 0.18:
                    issues.append(_issue(
                        "peep_shape_overlap", "major",
                        f"Character layer overlaps visual object {_object_name(obj)} by {overlap_ratio:.0%}.",
                        scene_id, str(getattr(shot, "shot_id", "?")),
                        [str(peep.get("id", "peep")), _object_name(obj)],
                    ))

    severities = {i["severity"] for i in issues}
    status = "FAIL" if "critical" in severities else ("WARN" if issues else "PASS")
    return {
        "scene_id": scene_id, "status": status,
        "issue_count": len(issues), "issues": issues,
    }
