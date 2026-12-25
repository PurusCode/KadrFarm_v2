"""P0 regression tests — fix critical bugs from code review."""
import json
import pytest
from pydantic import ValidationError

from kadrfarm.llm.schemas import SceneCompositionPlan, TextObject, TextContent, Event, ShapeObject


# ---------- 1. UnboundLocalError: caption без show/fade ----------

def test_caption_without_show_does_not_crash():
    """Caption с несколькими словами, БЕЗ события show/fade → fallback → no crash."""
    from kadrfarm.render.hyperframes import build_composition_html
    plan = SceneCompositionPlan.model_validate({
        "scene_id": "s_t", "title": "t",
        "shots": [{
            "shot_id": "sh1", "duration_ms": 3000,
            "composition": {"objects": [
                {"kind": "text", "role": "headline", "object_id": "h",
                 "content": {"text": "Заголовок"}, "x": 100, "y": 60,
                 "width": 1720, "font_size": 72, "color": "#eef4ff"},
                {"kind": "text", "role": "caption", "object_id": "c",
                 "content": {"text": "Привет мир это тест субтитров"},
                 "x": 120, "y": 840, "width": 1680, "font_size": 48,
                 "color": "#eef4ff"},
            ]},
            "speech_anchors": [],
            "events": [],   # ← НЕТ show/fade для caption
        }],
    })
    html = build_composition_html(plan, fps=25)
    assert "kf-word" in html
    assert "data-word-index" in html


# ---------- 2. _smart_rebuild: полное сравнение ----------

def _make_sb(goal="G", kp=None, dur=6000, narration="нар", visual_hint="h", title="t"):
    return {
        "title": "t",
        "scenes": [{
            "scene_id": "s_001", "title": title, "goal": goal,
            "target_duration_ms": dur, "narration": narration,
            "key_points": kp if kp is not None else ["k"], "visual_hint": visual_hint,
        }],
    }


def _setup_run(tmp_path, old_sb, new_sb, vid="abc12345678"):
    scripts_dir = tmp_path / "scripts"
    (scripts_dir / vid).mkdir(parents=True)
    (scripts_dir / vid / "storyboard.json").write_text(
        json.dumps(new_sb, ensure_ascii=False), encoding="utf-8")
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "run.json").write_text(
        json.dumps({"storyboard": old_sb, "scenes": {"s_001": {"status": "ok"}}},
                   ensure_ascii=False),
        encoding="utf-8")
    return run_dir, vid, scripts_dir


def test_smart_rebuild_detects_goal_change(tmp_path):
    from kadrfarm.review import _smart_rebuild
    run_dir, vid, sd = _setup_run(tmp_path, _make_sb(goal="OLD"), _make_sb(goal="NEW"))
    assert "s_001" in _smart_rebuild(run_dir, vid, sd)


def test_smart_rebuild_detects_key_points_change(tmp_path):
    from kadrfarm.review import _smart_rebuild
    run_dir, vid, sd = _setup_run(tmp_path, _make_sb(kp=["a", "b"]), _make_sb(kp=["a", "c"]))
    assert "s_001" in _smart_rebuild(run_dir, vid, sd)


def test_smart_rebuild_detects_duration_change(tmp_path):
    from kadrfarm.review import _smart_rebuild
    run_dir, vid, sd = _setup_run(tmp_path, _make_sb(dur=6000), _make_sb(dur=8000))
    assert "s_001" in _smart_rebuild(run_dir, vid, sd)


def test_smart_rebuild_detects_narration_change(tmp_path):
    from kadrfarm.review import _smart_rebuild
    run_dir, vid, sd = _setup_run(tmp_path, _make_sb(narration="a"), _make_sb(narration="b"))
    assert "s_001" in _smart_rebuild(run_dir, vid, sd)


def test_smart_rebuild_detects_visual_hint_change(tmp_path):
    from kadrfarm.review import _smart_rebuild
    run_dir, vid, sd = _setup_run(tmp_path, _make_sb(visual_hint="a"), _make_sb(visual_hint="b"))
    assert "s_001" in _smart_rebuild(run_dir, vid, sd)


def test_smart_rebuild_no_change(tmp_path):
    from kadrfarm.review import _smart_rebuild
    run_dir, vid, sd = _setup_run(tmp_path, _make_sb(), _make_sb())
    assert _smart_rebuild(run_dir, vid, sd) == []


# ---------- 3. move accepts from/to ----------

def test_move_accepts_from_to():
    ev = Event(event_id="e1", action="move", target_object_id="a",
               params={"from": [0.0, 0.0], "to": [0.5, 0.5]})
    assert ev.action == "move"


def test_move_rejects_target_size():
    with pytest.raises(ValidationError):
        Event(event_id="e1", action="move", target_object_id="a",
              params={"target_size": 100})


def test_move_rejects_invalid_from():
    with pytest.raises(ValidationError):
        Event(event_id="e1", action="move", target_object_id="a",
              params={"from": "bad", "to": [1, 1]})


# ---------- 4. contrast alpha (rgba panel) ----------

def test_dark_alpha_panel_not_light():
    from kadrfarm.render.hyperframes import _is_light_color
    assert _is_light_color("rgba(255, 95, 86, 0.45)") is False
    assert _is_light_color("rgba(74, 168, 255, 0.45)") is False
    assert _is_light_color("#ffdd55") is True
    assert _is_light_color("#ffffff") is True
    assert _is_light_color("#1e2430") is False