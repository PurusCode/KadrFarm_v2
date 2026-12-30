"""Reliable preparation and composition helpers for native hybrid layers.

This module deliberately keeps external layers (Mermaid and Open Peeps)
explicit: a layer is sent to Scene Director/Critic only after its asset exists.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import re
from pathlib import Path
from typing import Any

_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
log = logging.getLogger(__name__)
_CONNECTOR_TYPES = {"arrow", "line", "connector"}


def _safe_file_id(value: Any, label: str) -> str:
    text = str(value or "")
    if not _SAFE_ID.fullmatch(text):
        raise ValueError(f"Invalid {label} for hybrid asset filename: {text!r}")
    return text


def _asset_exists(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def _spec_hash(value: Any) -> str:
    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _asset_cache_hit(asset: Path, source_hash: str) -> bool:
    if not _asset_exists(asset):
        return False
    marker = asset.with_suffix(asset.suffix + ".sha256")
    try:
        return marker.is_file() and marker.read_text(encoding="ascii").strip() == source_hash
    except OSError:
        return False


def _write_asset_marker(asset: Path, source_hash: str) -> None:
    marker = asset.with_suffix(asset.suffix + ".sha256")
    marker.write_text(source_hash + "\n", encoding="ascii")


def prepare_hybrid_storyboard(storyboard, settings):
    """Prepare configured assets and return a storyboard with only real layers.

    Disabled layers are removed from the planning copy. Enabled layers are
    generated (or reused) before Scene Director runs. A requested layer that
    cannot be produced raises instead of silently pretending it is present.
    The caller should keep the original storyboard for persistence.
    """
    root = Path(settings.root).resolve()
    sketch_dir = root / "assets" / "sketch"
    peeps_dir = root / "assets" / "peeps"
    active_scenes = []

    sketch_enabled = int(getattr(settings, "kadr_sketch", 0) or 0) == 1
    peeps_enabled = int(getattr(settings, "kadr_peeps", 0) or 0) == 1
    undraw_enabled = int(getattr(settings, "kadr_undraw", 0) or 0) == 1
    if undraw_enabled:
        # Legacy .env files may still contain KADR_UNDRAW=1. The current
        # production profile intentionally does not download or render unDraw,
        # but an unused optional layer must never block native video rendering.
        log.warning(
            "KADR_UNDRAW=1 is ignored: unDraw is not part of the production "
            "profile; the scene will continue without an unDraw layer."
        )

    from .visual_layout import build_layout_contract, normalize_peeps_for_layout

    for scene in storyboard.scenes:
        updates = {"undraw": None}
        scene_id = _safe_file_id(scene.scene_id, "scene_id")

        sketch = getattr(scene, "sketch", None)
        if sketch_enabled and sketch:
            sketch_dir.mkdir(parents=True, exist_ok=True)
            target = sketch_dir / f"{scene_id}.png"
            sketch_hash = _spec_hash({"renderer": "mermaid-handdrawn-12.4.1-v2", "spec": sketch})
            if not _asset_cache_hit(target, sketch_hash):
                try:
                    from .mermaid_sketch import render_sketch
                    ok = render_sketch(sketch, target)
                except Exception as exc:
                    raise RuntimeError(
                        f"Mermaid layer for {scene_id} could not be rendered: {exc}"
                    ) from exc
                if not ok or not _asset_exists(target):
                    raise RuntimeError(
                        f"Mermaid layer for {scene_id} failed. No video was rendered; "
                        "check Playwright/Chromium and Mermaid availability."
                    )
                _write_asset_marker(target, sketch_hash)
        else:
            updates["sketch"] = None

        source_peeps = getattr(scene, "peeps", None) or []
        requested_peeps = source_peeps if peeps_enabled else []
        peep_contract = build_layout_contract(
            scene, sketch_active=bool(sketch_enabled and sketch),
            peeps_active=bool(requested_peeps),
        )
        # Reserve a feasible guide zone before downloading/rendering a person.
        # Comparison layouts intentionally omit the guide to protect both panels.
        planned_peeps = normalize_peeps_for_layout(
            scene, peep_contract, requested_peeps
        )
        if planned_peeps:
            peeps_dir.mkdir(parents=True, exist_ok=True)
            active_peeps = []
            for person_data in planned_peeps:
                person_data = dict(person_data)
                person_id = _safe_file_id(person_data.get("id"), "peep id")
                seed = str(person_data.get("seed") or "").strip()
                if not seed:
                    raise RuntimeError(f"Open Peeps character {person_id!r} has no seed")
                target = peeps_dir / f"{person_id}_{scene_id}.png"
                peeps_hash = _spec_hash({"renderer": "open-peeps-dicebear-v1", "seed": seed})
                if not _asset_cache_hit(target, peeps_hash):
                    try:
                        from .peeps_stage import render_peeps
                        ok = render_peeps(seed, target)
                    except Exception as exc:
                        raise RuntimeError(
                            f"Open Peeps layer {person_id}/{scene_id} failed: {exc}"
                        ) from exc
                    if not ok or not _asset_exists(target):
                        raise RuntimeError(
                            f"Open Peeps layer {person_id}/{scene_id} could not be rendered. "
                            "No video was rendered; check the configured local or remote asset source."
                        )
                    _write_asset_marker(target, peeps_hash)
                active_peeps.append(person_data)
            updates["peeps"] = active_peeps
        else:
            updates["peeps"] = None
        active_scenes.append(scene.model_copy(update=updates))

    return storyboard.model_copy(update={"scenes": active_scenes})


def _normal_label(value: Any) -> str:
    text = str(value or "").casefold().replace("ё", "е")
    return re.sub(r"[^a-z0-9а-я]+", "", text)


_LABEL_ALIASES = {
    "photos": "photos", "photo": "photos", "фото": "photos",
    "снимки": "photos", "фотографии": "photos", "фотография": "photos",
    "notes": "notes", "note": "notes", "заметки": "notes", "заметка": "notes",
    "files": "files", "file": "files", "файлы": "files", "файл": "files",
    "folder": "folder", "папка": "folder", "новаяпапка": "folder",
}


def _canonical_label(value: Any) -> str:
    normal = _normal_label(value)
    return _LABEL_ALIASES.get(normal, normal)


def _bbox(obj):
    try:
        x = float(getattr(obj, "x", 0) or 0)
        y = float(getattr(obj, "y", 0) or 0)
        w = float(getattr(obj, "width", 0) or 0)
        h = float(getattr(obj, "height", 0) or 0)
        if w <= 0 or h <= 0:
            return None
        return (x, y, x + w, y + h)
    except (TypeError, ValueError):
        return None


def _center_inside(obj, box) -> bool:
    own = _bbox(obj)
    if own is None:
        return False
    cx = (own[0] + own[2]) / 2
    cy = (own[1] + own[3]) / 2
    return box[0] <= cx <= box[2] and box[1] <= cy <= box[3]


def dedupe_sketch_flow_objects(plan, scene) -> int:
    """Choose one representation when Mermaid and native UI both show a flow.

    Simple native duplicate nodes/arrows are removed and the sketch layer stays.
    If native cards contain meaningful nested UI details, preserve that richer
    native composition and suppress the full-frame sketch overlay instead.
    The decision is scene-wide so multi-shot scenes remain consistent.
    """
    spec = getattr(scene, "sketch", None) or {}
    if str(spec.get("layout", "")).casefold() != "flow":
        return 0
    nodes = spec.get("nodes") or []
    edges = spec.get("edges") or []
    if len(nodes) < 3 or len(edges) < 2:
        return 0
    expected = {_canonical_label(n.get("label")) for n in nodes if isinstance(n, dict)}
    expected.discard("")
    if len(expected) < 3:
        return 0

    matched_shots = []
    detailed_native = False
    for shot in plan.shots:
        objects = list(shot.composition.objects)
        candidates = []
        for obj in objects:
            if getattr(obj, "kind", None) != "shape":
                continue
            if getattr(obj, "shape_type", None) != "ui":
                continue
            if getattr(obj, "ui_kind", None) not in {"flow_node", "card"}:
                continue
            if _canonical_label(getattr(obj, "label", None)) in expected:
                candidates.append(obj)

        threshold = max(3, math.ceil(len(expected) * 0.6))
        candidate_ids = {obj.object_id for obj in candidates}
        if len(candidate_ids) < threshold:
            continue

        connectors = [
            obj for obj in objects
            if getattr(obj, "kind", None) == "shape"
            and getattr(obj, "shape_type", None) in _CONNECTOR_TYPES
            and getattr(obj, "start_object_id", None) in candidate_ids
            and getattr(obj, "end_object_id", None) in candidate_ids
        ]
        if len(connectors) < 2:
            continue

        card_boxes = [
            box for obj in candidates
            if getattr(obj, "ui_kind", None) == "card"
            for box in [_bbox(obj)] if box is not None
        ]
        detail_children = []
        for obj in objects:
            if getattr(obj, "object_id", None) in candidate_ids:
                continue
            if (getattr(obj, "kind", None) == "shape"
                    and getattr(obj, "shape_type", None) in _CONNECTOR_TYPES):
                continue
            if any(_center_inside(obj, box) for box in card_boxes):
                detail_children.append(obj)

        matched_shots.append((shot, objects, candidate_ids))
        if len(detail_children) >= 2:
            detailed_native = True

    if not matched_shots:
        return 0

    if detailed_native:
        plan.render_sketch = False
        note = (
            "Hybrid flow: native UI cards contain additional scene details; "
            "the duplicate full-frame Mermaid layer is suppressed for this scene."
        )
        plan.notes = f"{plan.notes} {note}".strip() if plan.notes else note
        return 0

    removed_total = 0
    for shot, objects, candidate_ids in matched_shots:
        remove_ids = set(candidate_ids)
        for obj in objects:
            if (getattr(obj, "kind", None) == "shape"
                    and getattr(obj, "shape_type", None) in _CONNECTOR_TYPES):
                if (getattr(obj, "start_object_id", None) in candidate_ids
                        or getattr(obj, "end_object_id", None) in candidate_ids):
                    remove_ids.add(obj.object_id)
        shot.composition.objects = [
            obj for obj in objects if getattr(obj, "object_id", None) not in remove_ids
        ]
        shot.events = [ev for ev in shot.events if ev.target_object_id not in remove_ids]
        removed_total += len(remove_ids)

    if removed_total:
        plan.render_sketch = True
        note = f"Hybrid sketch: removed {removed_total} simple native flow duplicates; Mermaid layer retained."
        plan.notes = f"{plan.notes} {note}".strip() if plan.notes else note
    return removed_total


def enforce_sketch_composition_budget(plan, scene, *, overlap_threshold: float = 0.08) -> int:
    """Keep a Mermaid FLOW scene visually dominant and remove competing overlays.

    This is deliberately deterministic and idempotent. Headline and main
    narration caption remain native. Optional context such as a search bar may
    live in the dedicated query_bar zone; native objects inside the Mermaid
    zone are removed because they render above the diagram and obscure it.
    """
    spec = getattr(scene, "sketch", None) or {}
    if str(spec.get("layout", "")).casefold() != "flow":
        return 0
    if getattr(plan, "render_sketch", None) is False:
        return 0

    contract = getattr(plan, "layout_contract", None) or {}
    zones = contract.get("zones") or {}
    zone = zones.get("sketch") or zones.get("main_visual")
    try:
        zx, zy = float(zone["x"]), float(zone["y"])
        zw, zh = float(zone["width"]), float(zone["height"])
    except (TypeError, KeyError, ValueError):
        return 0
    if zw <= 0 or zh <= 0:
        return 0
    zone_rect = (zx, zy, zx + zw, zy + zh)
    caption_zone = zones.get("caption") or {}
    try:
        caption_top = float(caption_zone.get("y", 840))
    except (TypeError, ValueError):
        caption_top = 840.0

    removed_total = 0
    for shot in getattr(plan, "shots", []) or []:
        objects = list(getattr(getattr(shot, "composition", None), "objects", []) or [])
        remove_ids: set[str] = set()
        for obj in objects:
            object_id = str(getattr(obj, "object_id", "") or "")
            if not object_id:
                continue
            shape_type = getattr(obj, "shape_type", None)
            if shape_type in _CONNECTOR_TYPES:
                # The Mermaid graph already owns every process edge.
                remove_ids.add(object_id)
                continue

            rect = _bbox(obj)
            if rect is None:
                continue
            ix = max(0.0, min(rect[2], zone_rect[2]) - max(rect[0], zone_rect[0]))
            iy = max(0.0, min(rect[3], zone_rect[3]) - max(rect[1], zone_rect[1]))
            overlap = (ix * iy) / max(1.0, (rect[2] - rect[0]) * (rect[3] - rect[1]))
            if overlap < overlap_threshold:
                continue

            # Preserve the title and the main voice-over caption only. Any
            # extra label or foreground shape in this zone sits above Mermaid.
            role = getattr(obj, "role", None)
            if getattr(obj, "kind", None) == "text":
                text_top = rect[1]
                if role in {"headline", "title"}:
                    continue
                if role == "caption" and (
                    object_id.casefold() in {"caption", "main_caption", "narration"}
                    or text_top >= caption_top - 4
                ):
                    continue
            remove_ids.add(object_id)

        if not remove_ids:
            continue
        shot.composition.objects = [
            obj for obj in objects if str(getattr(obj, "object_id", "") or "") not in remove_ids
        ]
        shot.events = [
            event for event in (getattr(shot, "events", []) or [])
            if str(getattr(event, "target_object_id", "") or "") not in remove_ids
        ]
        removed_total += len(remove_ids)

    if removed_total:
        note = (
            f"Sketch FLOW guard: removed {removed_total} native overlays/connectors "
            "from the reserved Mermaid diagram area."
        )
        old_note = getattr(plan, "notes", None)
        plan.notes = f"{old_note} {note}".strip() if old_note else note
    return removed_total


def empty_panel_frame_ids(plan) -> list[str]:
    """Return panel_frame IDs that have no visual child inside their bounds."""
    empty = []
    for shot in plan.shots:
        objects = list(shot.composition.objects)
        for frame in objects:
            if (getattr(frame, "kind", None) != "shape"
                    or getattr(frame, "shape_type", None) != "ui"
                    or getattr(frame, "ui_kind", None) != "panel_frame"):
                continue
            box = _bbox(frame)
            if box is None:
                empty.append(frame.object_id)
                continue
            children = []
            for obj in objects:
                if getattr(obj, "object_id", None) == frame.object_id:
                    continue
                if (getattr(obj, "kind", None) == "shape"
                        and getattr(obj, "shape_type", None) in _CONNECTOR_TYPES):
                    continue
                if _center_inside(obj, box):
                    children.append(obj)
            if not children:
                empty.append(frame.object_id)
    return empty
