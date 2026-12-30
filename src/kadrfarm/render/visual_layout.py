"""Deterministic layout contracts for Sketch-Infographic scenes.

The language model chooses visual intent; this module owns safe frame regions.
All coordinates are absolute pixels in the 1920x1080 design frame.
"""
from __future__ import annotations

from typing import Any

FRAME_W = 1920
FRAME_H = 1080
VISUAL_MODES = {"hero", "flow", "comparison", "product_ui", "chart", "guide"}
_ARCHETYPE_MODE = {
    "FULLSCREEN": "hero",
    "FLOW": "flow",
    "SPLIT": "comparison",
    "RADIAL": "guide",
}


def _get(value: Any, name: str, default=None):
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def resolve_visual_mode(scene: Any) -> str:
    """Return a validated explicit mode, falling back to the old archetype."""
    mode = str(_get(scene, "visual_mode", "") or "").strip().lower()
    if mode in VISUAL_MODES:
        return mode
    archetype = str(_get(scene, "archetype", "FULLSCREEN") or "FULLSCREEN").upper()
    return _ARCHETYPE_MODE.get(archetype, "hero")


def build_layout_contract(
    scene: Any,
    *,
    sketch_active: bool = False,
    peeps_active: bool = False,
    frame_w: int = FRAME_W,
    frame_h: int = FRAME_H,
) -> dict:
    """Create stable named regions before Scene Director places objects."""
    sx, sy = frame_w / FRAME_W, frame_h / FRAME_H

    def box(x: float, y: float, w: float, h: float) -> dict[str, int]:
        return {
            "x": round(x * sx), "y": round(y * sy),
            "width": round(w * sx), "height": round(h * sy),
        }

    mode = resolve_visual_mode(scene)
    zones: dict[str, dict[str, int]] = {
        "title": box(100, 55, 1720, 115),
        "caption": box(120, 840, 1680, 125),
        "safe_frame": box(60, 55, 1800, 970),
    }

    if mode == "hero":
        zones["main_visual"] = box(280, 205, 1080 if peeps_active else 1320, 585)
        zones["support_left"] = box(90, 330, 250, 350)
        if not peeps_active:
            zones["support_right"] = box(1580, 330, 250, 350)
    elif mode == "flow":
        if sketch_active:
            # A generated flow diagram is the primary visual, not a small
            # side illustration. Reserve a full-width field and a separate
            # row for an optional query/search control above it.
            zones["query_bar"] = box(380, 190, 1160, 104)
            if peeps_active:
                zones["main_visual"] = box(150, 315, 1280, 440)
                zones["guide"] = box(1480, 330, 330, 400)
            else:
                zones["main_visual"] = box(170, 315, 1580, 440)
        else:
            # Native FLOW scenes retain the original split support layout.
            zones["main_visual"] = box(450, 305, 930, 345)
            zones["support_left"] = box(90, 300, 320, 420)
            if not peeps_active:
                zones["support_right"] = box(1450, 660, 360, 145)
    elif mode == "comparison":
        zones["left_panel"] = box(100, 210, 800, 590)
        zones["right_panel"] = box(1020, 210, 800, 590)
        zones["main_visual"] = box(100, 210, 1720, 590)
    elif mode == "product_ui":
        zones["main_visual"] = box(360, 190, 990 if peeps_active else 1200, 630)
        zones["support_left"] = box(90, 310, 260, 390)
        if not peeps_active:
            zones["support_right"] = box(1570, 310, 260, 390)
    elif mode == "chart":
        zones["main_visual"] = box(260, 205, 1080 if peeps_active else 1400, 600)
        zones["support_left"] = box(90, 330, 230, 330)
    else:  # guide
        zones["main_visual"] = box(140, 210, 1260, 600)
        zones["guide"] = box(1450, 330, 350, 470)

    if sketch_active:
        # Mermaid is placed only in this bounded region, never full-frame.
        zones["sketch"] = zones.get("main_visual", box(260, 220, 1400, 580)).copy()
    if peeps_active:
        zones.setdefault("guide", box(1460, 330, 350, 470))

    return {
        "version": 1,
        "mode": mode,
        "frame": {"width": frame_w, "height": frame_h},
        "zones": zones,
    }


def attach_layout_contract(plan: Any, scene: Any, *, sketch_active: bool, peeps_active: bool) -> dict:
    contract = build_layout_contract(
        scene, sketch_active=sketch_active, peeps_active=peeps_active,
    )
    plan.visual_mode = contract["mode"]
    plan.layout_contract = contract
    return contract


def normalize_peeps_for_layout(scene: Any, contract: dict, peeps: list[dict] | None = None) -> list[dict]:
    """Place optional recurring characters into the reserved guide zone.

    Comparison scenes intentionally omit the character because both panels
    need the full horizontal canvas. Other modes reserve a right-side guide rail.
    """
    import copy
    source = peeps if peeps is not None else (_get(scene, "peeps", []) or [])
    mode = contract.get("mode")
    if mode == "comparison":
        return []
    guide = (contract.get("zones") or {}).get("guide")
    if not isinstance(guide, dict):
        return [copy.deepcopy(p) for p in source]
    cx = (float(guide["x"]) + float(guide["width"]) / 2) / float(contract["frame"]["width"])
    cy = (float(guide["y"]) + float(guide["height"]) / 2) / float(contract["frame"]["height"])
    out = []
    for item in source:
        record = copy.deepcopy(item)
        record["x"], record["y"] = round(cx, 4), round(cy, 4)
        out.append(record)
    return out


def _layout_rect(obj: Any):
    try:
        x = float(_get(obj, "x", 0) or 0)
        y = float(_get(obj, "y", 0) or 0)
        w = float(_get(obj, "width", 0) or 0)
        h = float(_get(obj, "height", 0) or 0)
    except (TypeError, ValueError):
        return None
    if not all(__import__("math").isfinite(v) for v in (x, y, w, h)) or w <= 0 or h <= 0:
        return None
    return (x, y, x + w, y + h)


def _layout_intersects(a, b) -> bool:
    return (
        min(a[2], b[2]) > max(a[0], b[0])
        and min(a[3], b[3]) > max(a[1], b[1])
    )


def reflow_comparison_panel_notes(plan: Any) -> list[dict]:
    """Move panel footnotes that fell below their own panel back inside it.

    Comparison scenes have two panel-local explanatory captions plus one
    cross-panel takeaway. The latter belongs in the shared footer. If a
    panel-local caption is emitted below the panel, it collides with that
    takeaway. Reflow it into the empty bottom band of its matching panel.
    """
    contract = _get(plan, "layout_contract", {}) or {}
    mode = str(contract.get("mode") or _get(plan, "visual_mode", "")).lower()
    if mode != "comparison":
        return []

    repairs: list[dict] = []
    for shot in _get(plan, "shots", []) or []:
        objects = list(_get(_get(shot, "composition"), "objects", []) or [])
        panels = []
        for obj in objects:
            if _get(obj, "ui_kind") != "panel_frame":
                continue
            rect = _layout_rect(obj)
            if rect:
                panels.append((obj, rect))
        if not panels:
            continue

        for obj in objects:
            if _get(obj, "kind") != "text":
                continue
            if _get(obj, "role") not in {"caption", "label", "badge"}:
                continue
            rect = _layout_rect(obj)
            if not rect:
                continue
            cx = (rect[0] + rect[2]) / 2
            # Find a panel by horizontal containment. The caption must either
            # sit below that panel or extend beyond its lower edge.
            matches = [
                (panel, box) for panel, box in panels
                if box[0] + 12 <= cx <= box[2] - 12
                and (rect[1] >= box[3] - 8 or rect[3] > box[3] + 2)
                and (rect[2] - rect[0]) <= (box[2] - box[0]) - 32
            ]
            if not matches:
                continue
            panel, box = min(matches, key=lambda item: abs(cx - (item[1][0] + item[1][2]) / 2))
            width, height = rect[2] - rect[0], rect[3] - rect[1]
            new_x = max(box[0] + 16, min(rect[0], box[2] - width - 16))
            base_y = box[3] - height - 20
            # Search upward for a clear panel-local slot. Ignore the panel
            # frame itself; all other items are considered occupied.
            chosen_y = None
            candidate_y = base_y
            min_y = box[1] + 48
            while candidate_y >= min_y:
                candidate = (new_x, candidate_y, new_x + width, candidate_y + height)
                collision = False
                for other in objects:
                    if other is obj or other is panel:
                        continue
                    other_rect = _layout_rect(other)
                    if other_rect and _layout_intersects(candidate, other_rect):
                        collision = True
                        break
                if not collision:
                    chosen_y = candidate_y
                    break
                candidate_y -= max(12.0, height * 0.35)
            if chosen_y is None:
                continue
            old_x, old_y = float(_get(obj, "x", 0)), float(_get(obj, "y", 0))
            obj.x = round(new_x, 1)
            obj.y = round(chosen_y, 1)
            repairs.append({
                "object_id": str(_get(obj, "object_id", "?")),
                "from": [round(old_x, 1), round(old_y, 1)],
                "to": [round(new_x, 1), round(chosen_y, 1)],
                "reason": "panel_note_reflow",
            })

    if repairs:
        note = "Comparison layout reflow: " + ", ".join(
            f"{r['object_id']} {r['from']}→{r['to']}" for r in repairs
        )
        old_note = _get(plan, "notes", None)
        plan.notes = f"{old_note} {note}".strip() if old_note else note
    return repairs
