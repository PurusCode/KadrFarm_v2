"""Deterministic text-width fitting for absolute-positioned HyperFrames labels.

The Scene Director supplies intent and bounding boxes; this module prevents
one-line text from painting beyond the box when the chosen font is too large.
It is deliberately conservative and does not shrink narration captions, which
are designed to wrap across multiple lines.
"""
from __future__ import annotations

import math
from typing import Any


def _get(obj: Any, name: str, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _set(obj: Any, name: str, value: Any) -> None:
    if isinstance(obj, dict):
        obj[name] = value
    else:
        setattr(obj, name, value)


def _text(obj: Any) -> str:
    content = _get(obj, "content", {}) or {}
    return str(_get(content, "text", "") or "").strip()


def _char_units(char: str, role: str) -> float:
    """Approximate Segoe UI/Arial bold glyph width in em units.

    Wide Cyrillic glyphs are included explicitly because the project is
    primarily Russian-language; kinetic text is rendered uppercase.
    """
    if char.isspace():
        return 0.32
    if char in "ilIІі|!.,:;'`":
        return 0.30
    if char in "mwMWШЩЖЮФЫ":
        return 0.84
    if char in "()[]{}т":
        return 0.38
    if char.isdigit():
        return 0.56
    if char.isupper():
        return 0.68
    return 0.55


def estimate_single_line_width(text: str, font_size: float, role: str = "caption") -> float:
    """Conservative estimate of a bold one-line text run, in CSS pixels."""
    visible = str(text or "")
    if role == "kinetic":
        visible = visible.upper()
    units = sum(_char_units(ch, role) for ch in visible)
    # Add a safety factor for font fallback, stroke, kerning and bold weights.
    safety = 1.10 if role == "kinetic" else 1.06
    return units * max(1.0, float(font_size)) * safety


def iter_fit_candidates(plan: Any):
    for shot in (_get(plan, "shots", []) or []):
        narration = str(_get(shot, "narration_text", "") or "").strip()
        objects = _get(_get(shot, "composition", {}), "objects", []) or []
        for obj in objects:
            if _get(obj, "kind") != "text":
                continue
            role = str(_get(obj, "role", "caption") or "caption")
            object_id = str(_get(obj, "object_id", "?"))
            value = _text(obj)
            if not value:
                continue
            # The main narration caption is multi-line by design. Short panel
            # captions (e.g. "История карт") are one-line labels.
            is_main_caption = (role == "caption" and
                               (object_id == "caption" or (narration and value == narration)))
            if is_main_caption:
                continue
            if role in {"headline", "title", "kinetic", "label", "badge"} or role == "caption":
                yield obj, role, value


def available_width_for_role(width: float, role: str) -> float:
    padding = {"kinetic": 36, "headline": 28, "title": 28,
               "label": 52, "badge": 56, "caption": 20}.get(role, 28)
    return max(24.0, float(width) - padding)


def fit_text_objects(plan: Any) -> dict:
    """Shrink overflowing one-line text objects and return an audit report.

    This is a safe downward-only repair: it never enlarges text and never
    changes the wording, placement, timing or narration caption.
    """
    repairs: list[dict] = []
    unresolved: list[dict] = []
    for obj, role, value in iter_fit_candidates(plan):
        try:
            width = float(_get(obj, "width", 0) or 0)
            size = int(_get(obj, "font_size", 0) or 0)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(width) or width <= 0 or size <= 0:
            continue

        # Reserve room for stroke, label padding and the kinetic rotation.
        usable = available_width_for_role(width, role)
        estimate = estimate_single_line_width(value, size, role)
        if estimate <= usable:
            continue

        original = size
        minimum = {"kinetic": 44, "headline": 32, "title": 32,
                   "label": 18, "badge": 18, "caption": 18}.get(role, 18)
        fitted = max(minimum, min(original, int(math.floor(original * usable / estimate))))
        while fitted > minimum and estimate_single_line_width(value, fitted, role) > usable:
            fitted -= 1
        _set(obj, "font_size", fitted)
        fitted_width = estimate_single_line_width(value, fitted, role)
        item = {
            "object_id": str(_get(obj, "object_id", "?")),
            "role": role,
            "from_font_size": original,
            "to_font_size": fitted,
            "estimated_width_px": round(fitted_width, 1),
            "available_width_px": round(usable, 1),
        }
        repairs.append(item)
        if fitted_width > usable:
            unresolved.append({**item, "reason": "text still exceeds the safe width at the minimum font size"})

    if repairs:
        summary = ", ".join(
            f"{item['object_id']} {item['from_font_size']}→{item['to_font_size']} px"
            for item in repairs
        )
        note = "Text fit: " + summary
        previous = _get(plan, "notes", None)
        _set(plan, "notes", f"{previous} {note}".strip() if previous else note)

    return {
        "repairs": repairs,
        "unresolved": unresolved,
        "status": "WARN" if unresolved else "PASS",
    }
