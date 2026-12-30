import json
import logging
from pathlib import Path
from pydantic import ValidationError
from ..llm.client import LLMClient
from ..llm.schemas import SceneCompositionPlan, Storyboard
from ..numeric_evidence import contains_quantitative_claim
from ..render.hybrid_layers import (
    dedupe_sketch_flow_objects,
    enforce_sketch_composition_budget,
)
from ..render.visual_layout import attach_layout_contract
from ..render.composition_qa import resolve_sketch_conflicts
from .prompts import SCENE_SYSTEM_PROMPT, build_scene_user_prompt
from .critic import critique_scene, CriticResult, CRITIC_THRESHOLD, format_critic_feedback
import re

log = logging.getLogger(__name__)


class SceneDirectorError(RuntimeError):
    pass


_ACTION_ALIASES = {"appear": "show", "disappear": "hide"}


def _coerce_object(obj):
    if not isinstance(obj, dict):
        return obj
    obj = dict(obj)

    # content as string -> {"text": ...}
    if isinstance(obj.get("content"), str):
        obj["content"] = {"text": obj["content"]}
    elif "content" not in obj and "text" in obj:
        obj["content"] = {"text": obj.pop("text")}

    if "content" in obj and "kind" not in obj:
        obj["kind"] = "text"

    if obj.get("kind") == "shape" and "shape_type" not in obj:
        obj["shape_type"] = "rect"

    # Clamp to safe zone: 80..1840 x, 80..980 y
    try:
        x = float(obj.get("x", 0) or 0)
        y = float(obj.get("y", 0) or 0)
        w = float(obj.get("width", 0) or 0)
        h = float(obj.get("height", 0) or 0)
        if w > 0 and x + w > 1840:
            x = 1840 - w
        if h > 0 and y + h > 980:
            y = 980 - h
        if x < 80:
            x = 80
        if y < 80:
            y = 80
        obj["x"] = x
        obj["y"] = y
    except (TypeError, ValueError):
        pass

    # UI-устройства: жёсткие пропорции.
    if obj.get("shape_type") == "ui":
        ui_kind = obj.get("ui_kind")
        try:
            x = float(obj.get("x", 0) or 0)
            y = float(obj.get("y", 0) or 0)
            w = float(obj.get("width", 0) or 0)
            h = float(obj.get("height", 0) or 0)
            # phone — вертикальный: h >= 1.5 * w. Если LLM задала квадрат —
            # уменьшаем width (не растягиваем height, чтобы не вылезти за панель).
            if ui_kind == "phone" and w > 0 and h > 0 and h < w * 1.5:
                new_w = h / 1.65
                obj["width"] = round(new_w, 1)
                obj["x"] = round(x + (w - new_w) / 2, 1)
            # laptop — горизонтальный: w >= 1.3 * h.
            elif ui_kind == "laptop" and w > 0 and h > 0 and w < h * 1.3:
                new_h = w / 1.5
                obj["height"] = round(new_h, 1)
                obj["y"] = round(y + (h - new_h) / 2, 1)
        except (TypeError, ValueError):
            pass

    # кабели и провода — по умолчанию тёмные (белый текст на белом не читается)
    if obj.get("shape_type") in ("rect", "ui"):
        lbl = (str(obj.get("label") or "") + " " + str(obj.get("subtitle") or "")).lower()
        if any(kw in lbl for kw in ("кабел", "провод", "шнур", "cable", "wire", "cord")):
            obj["color"] = "#1e2430"

    return obj


def _coerce_event(ev, event_index: int, shot_index: int) -> dict:
    if not isinstance(ev, dict):
        return ev
    ev = dict(ev)
    if "event_id" not in ev:
        ev["event_id"] = f"ev_{shot_index}_{event_index}"
    act = ev.get("action")
    if isinstance(act, str) and act in _ACTION_ALIASES:
        ev["action"] = _ACTION_ALIASES[act]
    if "target_object_id" not in ev:
        for alias in ("object_id", "target", "target_id", "object"):
            if alias in ev:
                ev["target_object_id"] = ev.pop(alias)
                break
    if "start_ms" not in ev:
        for alias in ("timestamp_ms", "time_ms", "at_ms", "start", "time"):
            if alias in ev:
                ev["start_ms"] = int(ev.pop(alias))
                break
    if "duration_ms" not in ev:
        for alias in ("duration", "duration_seconds"):
            if alias in ev:
                v = float(ev.pop(alias))
                ev["duration_ms"] = int(v * 1000) if (alias == "duration_seconds" or v < 100) else int(v)
                break
    if ev.get("action") == "move" and "params" not in ev:
        ev["params"] = {}
    return ev


def _coerce_shot(shot, index: int, allowed_source_refs: set[str] | None = None) -> dict:
    if not isinstance(shot, dict):
        return shot
    shot = dict(shot)
    if "shot_id" not in shot:
        shot["shot_id"] = f"shot_{index+1:03d}"
    if "duration_ms" not in shot:
        for alias in ("duration", "duration_seconds"):
            if alias in shot:
                v = float(shot.pop(alias))
                shot["duration_ms"] = int(v * 1000) if (alias == "duration_seconds" or v < 100) else int(v)
                break
    if "duration_ms" not in shot:
        shot["duration_ms"] = 5000

    if "composition" not in shot and "objects" in shot:
        shot["composition"] = {"objects": shot.pop("objects")}
    elif isinstance(shot.get("composition"), list):
        shot["composition"] = {"objects": shot["composition"]}

    comp = shot.get("composition")
    if isinstance(comp, dict) and isinstance(comp.get("objects"), list):
        comp = dict(comp)
        comp["objects"] = [_coerce_object(o) for o in comp["objects"]]
        # card внутри phone — обрезаем до внутренних границ телефона
        phones = [o for o in comp["objects"]
                  if isinstance(o, dict)
                  and o.get("shape_type") == "ui"
                  and o.get("ui_kind") == "phone"]
        for o in comp["objects"]:
            if not (isinstance(o, dict)
                    and o.get("shape_type") == "ui"
                    and o.get("ui_kind") == "card"):
                continue
            try:
                ox = float(o.get("x", 0) or 0)
                oy = float(o.get("y", 0) or 0)
                ow = float(o.get("width", 0) or 0)
                oh = float(o.get("height", 0) or 0)
                ocx, ocy = ox + ow / 2, oy + oh / 2
            except (TypeError, ValueError):
                continue
            for ph in phones:
                try:
                    px = float(ph.get("x", 0) or 0)
                    py = float(ph.get("y", 0) or 0)
                    pw = float(ph.get("width", 0) or 0)
                    phh = float(ph.get("height", 0) or 0)
                except (TypeError, ValueError):
                    continue
                if not (px <= ocx <= px + pw and py <= ocy <= py + phh):
                    continue
                margin = 24
                o["x"] = px + margin
                o["y"] = py + margin + 40
                o["width"] = max(60, pw - 2 * margin)
                o["height"] = max(60, phh - 2 * margin - 60)
                break
        # TextObject, пересекающийся с ShapeObject (icon/card/rect/phone),
        # больше чем на 25% — сдвигаем text вниз (или уменьшаем font_size)
        def _bbox(o):
            try:
                x = float(o.get("x", 0) or 0)
                y = float(o.get("y", 0) or 0)
                w = float(o.get("width", 0) or 0)
                h = float(o.get("height", 0) or 0)
                return x, y, x + w, y + h
            except (TypeError, ValueError):
                return None

        def _overlap_ratio(a, b):
            ax1, ay1, ax2, ay2 = a
            bx1, by1, bx2, by2 = b
            ix1, iy1 = max(ax1, bx1), max(ay1, by1)
            ix2, iy2 = min(ax2, bx2), min(ay2, by2)
            if ix2 <= ix1 or iy2 <= iy1:
                return 0.0
            inter = (ix2 - ix1) * (iy2 - iy1)
            area_a = max(1.0, (ax2 - ax1) * (ay2 - ay1))
            return inter / area_a

        shape_objs = [
            o for o in comp["objects"]
            if isinstance(o, dict) and o.get("kind") == "shape"
        ]
        text_objs = [
            o for o in comp["objects"]
            if isinstance(o, dict) and o.get("kind") == "text"
        ]
        for txt in text_objs:
            tb = _bbox(txt)
            if not tb:
                continue
            text_h = tb[3] - tb[1]
            for shape in shape_objs:
                sb = _bbox(shape)
                if not sb:
                    continue
                if _overlap_ratio(tb, sb) < 0.10:
                    continue
                # текст пересекает shape — попытаться сдвинуть text вниз (свободное)
                shape_h = sb[3] - sb[1]
                new_y = sb[3] + 20
                if new_y + text_h > 980:
                    # не влезает — уменьшаем font_size
                    fs = int(txt.get("font_size", 48) or 48)
                    if fs > 22:
                        txt["font_size"] = max(22, min(28, int(fs * 0.4)))
                        # пересчитать tb (высота уменьшилась, но позиция та же)
                else:
                    txt["y"] = round(new_y, 1)
                break  # хватит одного shape            
        shot["composition"] = comp
        # icon, пересекающий text (label/caption/headline) — сдвигаем icon
        objs = comp["objects"]
        text_objs = [
            o for o in objs
            if isinstance(o, dict) and o.get("kind") == "text"
        ]

        def _bbox(o):
            try:
                x = float(o.get("x", 0) or 0)
                y = float(o.get("y", 0) or 0)
                w = float(o.get("width", 0) or 0)
                h = float(o.get("height", 0) or 0)
                return x, y, x + w, y + h
            except (TypeError, ValueError):
                return None

        def _overlap_ratio(a, b):
            ax1, ay1, ax2, ay2 = a
            bx1, by1, bx2, by2 = b
            ix1, iy1 = max(ax1, bx1), max(ay1, by1)
            ix2, iy2 = min(ax2, bx2), min(ay2, by2)
            if ix2 <= ix1 or iy2 <= iy1:
                return 0.0
            inter = (ix2 - ix1) * (iy2 - iy1)
            area_a = max(1.0, (ax2 - ax1) * (ay2 - ay1))
            return inter / area_a

        for icon in objs:
            if not (isinstance(icon, dict)
                    and icon.get("shape_type") == "ui"
                    and icon.get("ui_kind") == "icon"):
                continue
            icon_box = _bbox(icon)
            if not icon_box:
                continue
            # найти text, который пересекается с icon
            overlapping_texts = []
            for txt in text_objs:
                tb = _bbox(txt)
                if not tb:
                    continue
                ratio = _overlap_ratio(icon_box, tb)
                if ratio > 0.15:
                    overlapping_texts.append((txt, tb, ratio))
            if not overlapping_texts:
                continue
            # взять самый крупный text (по площади) — у него, скорее всего, большой шрифт
            overlapping_texts.sort(key=lambda x: (x[1][2] - x[1][0]) * (x[1][3] - x[1][1]), reverse=True)
            biggest_txt, tbox, _ = overlapping_texts[0]
            # сдвинуть icon вверх (выше text) — если есть место, иначе вниз
            try:
                ix1, iy1, ix2, iy2 = icon_box
                icon_h = iy2 - iy1
                new_y = tbox[1] - icon_h - 20  # выше text
                if new_y < 120:
                    new_y = tbox[3] + 20  # если сверху нет места — вниз
                if new_y + icon_h > 980:
                    new_y = max(120, tbox[1] - icon_h - 20)  # fallback — вверх
                icon["y"] = round(new_y, 1)
            except (TypeError, ValueError):
                pass

        # icon, пересекающийся с timeline — сдвигаем icon ВНИЗ (под timeline),
        # чтобы он не перекрывал label'ы (они на 46px выше bbox timeline)
        timeline_objs = [
            o for o in comp["objects"]
            if isinstance(o, dict)
            and o.get("shape_type") == "ui"
            and o.get("ui_kind") == "timeline"
        ]
        for icon in comp["objects"]:
            if not (isinstance(icon, dict)
                    and icon.get("shape_type") == "ui"
                    and icon.get("ui_kind") == "icon"):
                continue
            ib = _bbox(icon)
            if not ib:
                continue
            for tl in timeline_objs:
                tb = _bbox(tl)
                if not tb:
                    continue
                # расширяем bbox timeline вверх на 60px — там label'ы
                tb_ext = (tb[0], tb[1] - 60, tb[2], tb[3])
                if _overlap_ratio(ib, tb_ext) < 0.05:
                    continue
                try:
                    icon_h = ib[3] - ib[1]
                    # пробуем вверх, если хватает места (не лезем на headline)
                    new_y = tb[1] - 130 - icon_h
                    if new_y >= 200:
                        icon["y"] = round(new_y, 1)
                    else:
                        # иначе — вниз под timeline
                        new_y = tb[3] + 30
                        if new_y + icon_h > 980:
                            new_y = max(200, tb[1] - 130 - icon_h)
                        icon["y"] = round(new_y, 1)
                except (TypeError, ValueError):
                    pass
                break
        # P1f: panel_frame — контейнер. Label/subtitle рендерятся в верхней полосе
        # (padding-top 14 + текст 28+18+margin). Дети (list_row, chat_bubble, ...)
        # не должны попадать в эту полосу, иначе label перекрывает содержимое.
        panel_frames = [
            o for o in comp["objects"]
            if isinstance(o, dict)
            and o.get("shape_type") == "ui"
            and o.get("ui_kind") == "panel_frame"
        ]
        for pf in panel_frames:
            try:
                px = float(pf.get("x", 0) or 0)
                py = float(pf.get("y", 0) or 0)
                pw = float(pf.get("width", 0) or 0)
                ph = float(pf.get("height", 0) or 0)
            except (TypeError, ValueError):
                continue
            # label zone: 14 (padding) + 28 (label font) + 10 (margin) + 18 (subtitle) + 16 = ~90
            # если subtitle нет — только label: 14 + 28 + 16 = ~60
            label_zone = 90 if pf.get("subtitle") else 60
            for o in comp["objects"]:
                if o is pf or not isinstance(o, dict):
                    continue
                try:
                    ox = float(o.get("x", 0) or 0)
                    oy = float(o.get("y", 0) or 0)
                    ow = float(o.get("width", 0) or 0)
                    oh = float(o.get("height", 0) or 0)
                except (TypeError, ValueError):
                    continue
                # центр объекта внутри panel_frame?
                cx, cy = ox + ow / 2, oy + oh / 2
                if not (px <= cx <= px + pw and py <= cy <= py + ph):
                    continue
                # объект залезает в label-зону?
                if oy < py + label_zone:
                    o["y"] = round(py + label_zone, 1)            
        # Motif-объекты (сфера-курсор, шар-мотив): это акцент, не центральный объект.
        # Промпт говорит «соблюдать visual_motif», но LLM иногда лепит сферу 300×300
        # в центр поверх ChatGPT/gauge/панелей. Принудительно: ≤140px, без label,
        # в угол если перекрывает контент >20%.
        motif_kws = ("сфера", "мотив", "motif", "sphere")
        for o in comp["objects"]:
            if not isinstance(o, dict):
                continue
            olbl = str(o.get("label") or "").lower()
            if not any(kw in olbl for kw in motif_kws):
                continue
            # 1. Ограничить размер
            try:
                w = float(o.get("width", 0) or 0)
                h = float(o.get("height", 0) or 0)
                MAX_MOTIF = 140
                if w > MAX_MOTIF or h > MAX_MOTIF:
                    k = MAX_MOTIF / max(w, h)
                    o["width"] = round(w * k, 1)
                    o["height"] = round(h * k, 1)
            except (TypeError, ValueError):
                pass
            # 2. Убрать служебный label — зрителю он ни о чём не говорит
            o["label"] = None
            # 3. Если перекрывает контент >20% — сдвинуть в свободный угол
            mb = _bbox(o)
            if not mb:
                continue
            worst = 0.0
            for other in comp["objects"]:
                if other is o or not isinstance(other, dict):
                    continue
                ob = _bbox(other)
                if ob:
                    worst = max(worst, _overlap_ratio(mb, ob))
            if worst > 0.2:
                for cx, cy in ((1690.0, 170.0), (90.0, 170.0),
                               (1690.0, 760.0), (90.0, 760.0)):
                    o["x"] = cx
                    o["y"] = cy
                    mb2 = _bbox(o)
                    conflict = False
                    for other in comp["objects"]:
                        if other is o or not isinstance(other, dict):
                            continue
                        ob = _bbox(other)
                        if ob and _overlap_ratio(mb2, ob) > 0.2:
                            conflict = True
                            break
                    if not conflict:
                        break            
        # A2 (P0-fix): external objects overlapping panel_frame LABEL zone (top 90px)
        # Move external object UP (if space), else DOWN
        _panel_frames_a2 = [
            o for o in comp["objects"]
            if isinstance(o, dict)
            and o.get("shape_type") == "ui"
            and o.get("ui_kind") == "panel_frame"
        ]
        for _pf in _panel_frames_a2:
            try:
                _px = float(_pf.get("x", 0) or 0)
                _py = float(_pf.get("y", 0) or 0)
                _pw = float(_pf.get("width", 0) or 0)
                _ph = float(_pf.get("height", 0) or 0)
            except (TypeError, ValueError):
                continue
            _label_bbox = (_px, _py, _px + _pw, _py + 90)
            for _obj in comp["objects"]:
                if _obj is _pf or not isinstance(_obj, dict):
                    continue
                try:
                    _ox = float(_obj.get("x", 0) or 0)
                    _oy = float(_obj.get("y", 0) or 0)
                    _ow = float(_obj.get("width", 0) or 0)
                    _oh = float(_obj.get("height", 0) or 0)
                except (TypeError, ValueError):
                    continue
                # skip children of this panel_frame (bbox inside panel)
                if (_ox >= _px and _ox + _ow <= _px + _pw
                        and _oy >= _py and _oy + _oh <= _py + _ph):
                    continue
                if _overlap_ratio((_ox, _oy, _ox + _ow, _oy + _oh), _label_bbox) > 0.15:
                    # try move UP (above panel)
                    _new_y = _py - _oh - 20
                    if _new_y >= 80:
                        _obj["y"] = round(_new_y, 1)
                        continue
                    # try move DOWN (below panel)
                    _new_y = _py + _ph + 20
                    if _new_y + _oh <= 980:
                        _obj["y"] = round(_new_y, 1)

        # A3 (P0-fix): character must not overlap narration_box (text priority)
        _narration_boxes_a3 = [
            o for o in comp["objects"]
            if isinstance(o, dict)
            and o.get("shape_type") == "ui"
            and o.get("ui_kind") == "narration_box"
        ]
        _characters_a3 = [
            o for o in comp["objects"]
            if isinstance(o, dict)
            and o.get("shape_type") == "ui"
            and o.get("ui_kind") == "character"
        ]
        for _ch in _characters_a3:
            try:
                _cx = float(_ch.get("x", 0) or 0)
                _cy = float(_ch.get("y", 0) or 0)
                _cw = float(_ch.get("width", 0) or 0)
                _chh = float(_ch.get("height", 0) or 0)
            except (TypeError, ValueError):
                continue
            _ch_bbox = (_cx, _cy, _cx + _cw, _cy + _chh)
            for _nb in _narration_boxes_a3:
                try:
                    _nx = float(_nb.get("x", 0) or 0)
                    _ny = float(_nb.get("y", 0) or 0)
                    _nw = float(_nb.get("width", 0) or 0)
                    _nh = float(_nb.get("height", 0) or 0)
                except (TypeError, ValueError):
                    continue
                _nb_bbox = (_nx, _ny, _nx + _nw, _ny + _nh)
                if _overlap_ratio(_ch_bbox, _nb_bbox) > 0.10:
                    # try move LEFT of narration_box
                    _new_x = _nx - _cw - 20
                    if _new_x >= 80:
                        _ch["x"] = round(_new_x, 1)
                        _ch_bbox = (_new_x, _cy, _new_x + _cw, _cy + _chh)
                        continue
                    # try RIGHT
                    _new_x = _nx + _nw + 20
                    if _new_x + _cw <= 1840:
                        _ch["x"] = round(_new_x, 1)
                        _ch_bbox = (_new_x, _cy, _new_x + _cw, _cy + _chh)
                        continue
                    # try UP
                    _new_y = _ny - _chh - 20
                    if _new_y >= 80:
                        _ch["y"] = round(_new_y, 1)
                        _ch_bbox = (_cx, _new_y, _cx + _cw, _new_y + _chh)
                        continue
                                            
    if isinstance(shot.get("events"), list):
        shot["events"] = [_coerce_event(e, j, index) for j, e in enumerate(shot["events"])]
        # P0.2: валидация — события не должны выходить за shot.duration_ms.
        # Если событие стартует после конца шота или вылезает за границу —
        # клипуем. Работает и в recalc, и в make_scene_plan.
        _dur = shot.get("duration_ms") or 0
        if _dur > 0:
            for _ev in shot["events"]:
                if not isinstance(_ev, dict):
                    continue
                try:
                    _st = int(_ev.get("start_ms", 0) or 0)
                    _dm = int(_ev.get("duration_ms", 500) or 500)
                except (TypeError, ValueError):
                    continue
                if _st < 0:
                    _ev["start_ms"] = 0
                    _st = 0
                if _st >= _dur:
                    # событие стартует в/после конца шота — сдвигаем к концу
                    _new_st = max(0, _dur - 500)
                    log.warning(
                        "P0.2: event %s (shot %s): start_ms=%d >= duration_ms=%d — "
                        "clamping to %d",
                        _ev.get("event_id"), shot.get("shot_id"), _st, _dur, _new_st,
                    )
                    _ev["start_ms"] = _new_st
                    _st = _new_st
                if _st + _dm > _dur:
                    _ev["duration_ms"] = max(50, _dur - _st)

    if not shot.get("narration_text"):
        for o in shot.get("composition", {}).get("objects", []):
            if isinstance(o, dict) and o.get("kind") == "text":
                if o.get("role") in ("caption", "badge"):
                    shot["narration_text"] = (o.get("content") or {}).get("text", "")
                    break
        if not shot.get("narration_text"):
            for o in shot.get("composition", {}).get("objects", []):
                if isinstance(o, dict) and o.get("kind") == "text":
                    shot["narration_text"] = (o.get("content") or {}).get("text", "")
                    break

    _strip_fabricated_numbers(shot, allowed_source_refs or set())
    return shot

def _strip_fabricated_numbers(shot: dict, allowed_source_refs: set[str] | None = None) -> None:
    """Remove unsupported quantitative encodings; never replace them with zero.

    Spoken narration containing an unrelated number is NOT evidence for every
    gauge, progress bar or chart in the same shot. A visual data value needs an
    explicit value_source_ref present in the storyboard scene's allow-list.
    """
    allowed = set(allowed_source_refs or ())
    comp = shot.get("composition")
    if not isinstance(comp, dict):
        return
    objs = comp.get("objects")
    if not isinstance(objs, list):
        return

    for obj in objs:
        if not isinstance(obj, dict) or obj.get("shape_type") != "ui":
            continue
        ui_kind = obj.get("ui_kind")
        if ui_kind not in {"gauge", "progress", "stat_card", "chart_bars", "chart_line"}:
            continue
        source_ref = str(obj.get("value_source_ref") or "")
        trusted = bool(source_ref and source_ref in allowed)
        has_numeric_label = contains_quantitative_claim(
            f"{obj.get('label') or ''} {obj.get('subtitle') or ''}"
        )
        if not trusted:
            if obj.get("value") is not None:
                log.warning(
                    "numeric visual value removed: object=%s ui_kind=%s value=%r; "
                    "value_source_ref is absent or not allowed",
                    obj.get("object_id"), ui_kind, obj.get("value"),
                )
                obj.pop("value", None)
            if obj.get("values") is not None:
                log.warning(
                    "numeric chart series removed: object=%s ui_kind=%s; "
                    "value_source_ref is absent or not allowed",
                    obj.get("object_id"), ui_kind,
                )
                obj.pop("values", None)
            if has_numeric_label:
                if contains_quantitative_claim(obj.get("label") or ""):
                    obj["label"] = None
                if contains_quantitative_claim(obj.get("subtitle") or ""):
                    obj["subtitle"] = None


def _coerce_llm_output(data: dict, allowed_source_refs: set[str] | None = None) -> dict:
    if not isinstance(data, dict):
        return data
    data = dict(data)
    if isinstance(data.get("shots"), list):
        data["shots"] = [
            _coerce_shot(s, i, allowed_source_refs)
            for i, s in enumerate(data["shots"])
        ]
    return data

def _has_development_events(plan: SceneCompositionPlan) -> bool:
    """True if scene has events beyond initial show/fade (i.e. animates over time)."""
    development = {"move", "scale", "rotate", "hide"}
    for shot in plan.shots:
        for ev in shot.events:
            if ev.action in development:
                return True
    return False

def _numeric_evidence_issues(plan: SceneCompositionPlan, scene) -> list[str]:
    """Check that numeric text uses only evidence IDs declared by Script Writer."""
    allowed = set(getattr(scene, "source_refs", []) or [])
    issues: list[str] = []
    for shot in plan.shots:
        narration = str(getattr(shot, "narration_text", "") or "")
        if contains_quantitative_claim(narration):
            narration_refs = set(getattr(shot, "narration_source_refs", []) or [])
            if not (narration_refs & allowed):
                issues.append(
                    f"numeric narration in shot {getattr(shot, 'shot_id', '?')} "
                    "has no allowed narration_source_refs"
                )
            elif narration_refs - allowed:
                issues.append(
                    f"numeric narration in shot {getattr(shot, 'shot_id', '?')} "
                    "cites undeclared source_refs"
                )
        for obj in shot.composition.objects:
            if getattr(obj, "kind", None) == "text":
                content = getattr(obj, "content", None)
                text = str(getattr(content, "text", "") or "")
                if contains_quantitative_claim(text):
                    refs = set(getattr(content, "source_refs", []) or [])
                    text_ref = getattr(content, "text_source_ref", None)
                    if text_ref:
                        refs.add(str(text_ref))
                    if not (refs & allowed):
                        issues.append(
                            f"numeric text {getattr(obj, 'object_id', '?')} has no allowed source_ref"
                        )
                    elif refs - allowed:
                        issues.append(
                            f"numeric text {getattr(obj, 'object_id', '?')} cites undeclared source_refs"
                        )
            elif getattr(obj, "kind", None) == "shape":
                value = getattr(obj, "value", None)
                values = getattr(obj, "values", None)
                if value is not None or values is not None:
                    ref = getattr(obj, "value_source_ref", None)
                    if ref not in allowed:
                        issues.append(
                            f"quantitative visual {getattr(obj, 'object_id', '?')} "
                            "has no allowed value_source_ref"
                        )
    return issues


def make_scene_plan(
    llm: LLMClient,
    storyboard: Storyboard,
    scene_index: int,
    completed_plans: list[SceneCompositionPlan],
    max_attempts: int = 2,
    max_critic_retries: int = 0,
    dump_dir: Path | None = None,
) -> SceneCompositionPlan:
    """P1a: + Director Critic с severity-based should_retry и re-critique после retry."""
    completed_dicts = [p.model_dump(mode="json") for p in completed_plans]
    messages = [
        {"role": "system", "content": SCENE_SYSTEM_PROMPT},
        {"role": "user", "content": build_scene_user_prompt(
            storyboard.model_dump(mode="json"), scene_index, completed_dicts)},
    ]
    scene_id = storyboard.scenes[scene_index].scene_id
    _sc = storyboard.scenes[scene_index]
    log.info(
        "scene %s: sketch=%s peeps=%s",
        scene_id,
        bool(getattr(_sc, "sketch", None)),
        bool(getattr(_sc, "peeps", None)),
    )    
    last_err: Exception | None = None

    validation_fails = 0
    critic_retries_used = 0
    last_valid_plan: SceneCompositionPlan | None = None
    last_critic = None
    attempt = 0

    while True:
        attempt += 1
        data = llm.creative_json(messages)
        if dump_dir is not None:
            try:
                dump_dir.mkdir(parents=True, exist_ok=True)
                (dump_dir / f"scene_{scene_id}_attempt{attempt}_raw.json").write_text(
                    json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception:
                pass

        allowed_source_refs = set(getattr(_sc, "source_refs", []) or [])
        coerced = _coerce_llm_output(data, allowed_source_refs)
        try:
            plan = SceneCompositionPlan.model_validate(coerced)
        except ValidationError as exc:
            last_err = exc
            validation_fails += 1
            log.warning("scene plan validation failed (attempt %d, fail %d/%d): %s",
                        attempt, validation_fails, max_attempts, exc)
            if validation_fails >= max_attempts:
                if last_valid_plan is not None:
                    log.warning("scene %s: validation attempts exhausted, "
                                "falling back to last valid plan", scene_id)
                    return last_valid_plan
                raise SceneDirectorError(
                    f"scene plan rejected after {validation_fails} validation attempts: {last_err}")
            messages.append({"role": "assistant", "content": json.dumps(data, ensure_ascii=False)})
            messages.append({"role": "user", "content":
                f"Ответ не прошёл валидацию:\n{exc}\n\n"
                "Исправь и верни JSON строго по примеру из системного сообщения. "
                "Проверь: role у текста, label у фигур, narration_text, "
                "event_id/action/target_object_id/start_ms/duration_ms/params."})
            continue

        evidence_issues = _numeric_evidence_issues(plan, _sc)
        if evidence_issues:
            last_err = SceneDirectorError("; ".join(evidence_issues))
            validation_fails += 1
            log.warning("scene %s: numeric evidence validation failed: %s", scene_id, last_err)
            if validation_fails >= max_attempts:
                if last_valid_plan is not None:
                    return last_valid_plan
                raise SceneDirectorError(
                    f"scene plan rejected after {validation_fails} attempts: {last_err}"
                )
            messages.append({"role": "assistant", "content": json.dumps(data, ensure_ascii=False)})
            messages.append({"role": "user", "content":
                "Числовые утверждения не имеют допустимых источников: "
                + "; ".join(evidence_issues)
                + ". Удали неподтверждённые числа или используй только source_refs "
                  "из текущей сцены. Для визуальных gauge/progress/chart укажи "
                  "value_source_ref с точным ID из source_refs. Верни полный JSON."
            })
            continue

        if plan.continuity_ref and plan.continuity_ref.previous_scene_id:
            known = {p.scene_id for p in completed_plans}
            if plan.continuity_ref.previous_scene_id not in known:
                last_err = SceneDirectorError(
                    f"continuity_ref.previous_scene_id={plan.continuity_ref.previous_scene_id!r} "
                    f"not in completed scenes {sorted(known)}")
                validation_fails += 1
                if validation_fails >= max_attempts:
                    if last_valid_plan is not None:
                        return last_valid_plan
                    raise SceneDirectorError(
                        f"scene plan rejected after {validation_fails} attempts: {last_err}")
                messages.append({"role": "assistant", "content": json.dumps(data, ensure_ascii=False)})
                messages.append({"role": "user", "content":
                    f"Ошибка continuity: {last_err}. Установи continuity_ref в null."})
                continue

        # Pass the same deterministic layout contract and style system to
        # Critic and renderer. These fields are not left to free-form coordinates.
        active_scene = storyboard.scenes[scene_index]
        plan.style_bible = storyboard.style_bible
        attach_layout_contract(
            plan, active_scene,
            sketch_active=bool(getattr(active_scene, "sketch", None)),
            peeps_active=bool(getattr(active_scene, "peeps", None)),
        )

        # If Mermaid and native UI represent the same flow, choose one source.
        removed_hybrid = dedupe_sketch_flow_objects(plan, active_scene)
        if removed_hybrid:
            log.info(
                "scene %s: removed %d native objects duplicated by sketch layer",
                scene_id, removed_hybrid,
            )
        removed_overlays = enforce_sketch_composition_budget(plan, active_scene)
        if removed_overlays:
            log.info(
                "scene %s: FLOW sketch guard removed %d competing native objects",
                scene_id, removed_overlays,
            )
        sketch_conflicts = resolve_sketch_conflicts(plan)
        if sketch_conflicts:
            log.info("scene %s: suppressed Mermaid due to competing native objects: %s",
                     scene_id, ", ".join(sketch_conflicts))

        last_valid_plan = plan

        if not _has_development_events(plan):
            log.warning(
                "scene %s: no development events (only show/fade). "
                "Composition will look static after intro.",
                scene_id,
            )

        # === P1a: initial critic (only if retry slots left) ===
        if critic_retries_used < max_critic_retries:
            try:
                critic = critique_scene(llm, storyboard, scene_index, plan)
            except Exception as crit_exc:
                log.warning("scene %s: critic failed (%s), accepting plan as-is",
                            scene_id, crit_exc)
                return plan

            last_critic = critic
            if dump_dir is not None:
                try:
                    dump_dir.mkdir(parents=True, exist_ok=True)
                    (dump_dir / f"scene_{scene_id}_critic_initial.json").write_text(
                        json.dumps({
                            "score": critic.score,
                            "should_retry": critic.should_retry,
                            "issues": critic.issues,
                            "suggestions": critic.suggestions,
                            "raw": critic.raw,
                        }, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                except Exception:
                    pass

            if not critic.should_retry and critic.score >= CRITIC_THRESHOLD:
                log.info("scene %s: critic OK (score=%.2f)", scene_id, critic.score)
                return plan

            critic_retries_used += 1
            issues_preview = "; ".join(
                (it["text"] if isinstance(it, dict) else str(it))
                for it in critic.issues[:3]
            ) if critic.issues else "(none)"
            log.warning(
                "scene %s: critic score=%.2f should_retry=%s (retry %d/%d). Issues: %s",
                scene_id, critic.score, critic.should_retry,
                critic_retries_used, max_critic_retries, issues_preview,
            )
            messages.append({"role": "assistant", "content": json.dumps(data, ensure_ascii=False)})
            messages.append({"role": "user", "content": format_critic_feedback(critic)})
            continue

        # === P1a: recheck after retry ===
        if last_critic is not None:
            try:
                recheck = critique_scene(llm, storyboard, scene_index, plan)
                if dump_dir is not None:
                    try:
                        (dump_dir / f"scene_{scene_id}_critic_recheck.json").write_text(
                            json.dumps({
                                "initial_score": last_critic.score,
                                "initial_should_retry": last_critic.should_retry,
                                "recheck_score": recheck.score,
                                "recheck_should_retry": recheck.should_retry,
                                "issues": recheck.issues,
                                "suggestions": recheck.suggestions,
                            }, ensure_ascii=False, indent=2),
                            encoding="utf-8",
                        )
                    except Exception:
                        pass

                if not recheck.should_retry and recheck.score >= CRITIC_THRESHOLD:
                    log.info(
                        "scene %s: critic recheck OK (was %.2f → now %.2f)",
                        scene_id, last_critic.score, recheck.score,
                    )
                    return plan

                log.warning(
                    "scene %s: critic recheck still %.2f should_retry=%s (was %.2f), "
                    "accepting plan anyway (kadr_strict_critic=0)",
                    scene_id, recheck.score, recheck.should_retry, last_critic.score,
                )
                last_critic = recheck
            except Exception as exc:
                log.warning(
                    "scene %s: critic recheck failed (%s), accepting plan "
                    "(initial score %.2f)",
                    scene_id, exc, last_critic.score,
                )

            s = getattr(llm, "s", None)
            strict = bool(getattr(s, "kadr_strict_critic", 0)) if s else False
            if strict and last_critic is not None and (
                last_critic.should_retry or last_critic.score < CRITIC_THRESHOLD
            ):
                raise SceneDirectorError(
                    f"scene {scene_id}: critic still unhappy after retry "
                    f"(score={last_critic.score:.2f}, "
                    f"should_retry={last_critic.should_retry}, strict mode)")

        return plan