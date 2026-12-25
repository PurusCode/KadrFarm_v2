"""P1 tests — Global Visual Plan (visual_motif + archetype per scene)."""
import pytest
from pydantic import ValidationError

from kadrfarm.llm.schemas import Storyboard, StoryboardScene


def test_storyboard_defaults_archetype():
    sb = Storyboard.model_validate({
        "title": "Test",
        "scenes": [{"scene_id": "s_001", "title": "t", "goal": "g"}],
    })
    assert sb.scenes[0].archetype == "FULLSCREEN"
    assert sb.visual_motif == ""


def test_storyboard_archetype_valid():
    sb = Storyboard.model_validate({
        "title": "Test",
        "visual_motif": "cable and ferrite",
        "scenes": [{
            "scene_id": "s_001", "title": "t", "goal": "g",
            "archetype": "SPLIT",
        }],
    })
    assert sb.scenes[0].archetype == "SPLIT"
    assert sb.visual_motif == "cable and ferrite"


def test_storyboard_archetype_invalid():
    with pytest.raises(ValidationError):
        Storyboard.model_validate({
            "title": "Test",
            "scenes": [{
                "scene_id": "s_001", "title": "t", "goal": "g",
                "archetype": "UNKNOWN",
            }],
        })


def test_archetype_in_user_prompt():
    from kadrfarm.director.prompts import build_scene_user_prompt
    sb = {
        "title": "T",
        "visual_motif": "cable and ferrite",
        "scenes": [{
            "scene_id": "s_001", "title": "t", "goal": "g",
            "archetype": "RADIAL",
            "narration": "test", "key_points": ["a"], "visual_hint": "h",
        }],
    }
    prompt = build_scene_user_prompt(sb, 0, [])
    assert "RADIAL" in prompt
    assert "cable and ferrite" in prompt


def test_archetypes_in_system_prompt():
    from kadrfarm.director.prompts import SCENE_SYSTEM_PROMPT
    for arch in ("FULLSCREEN", "SPLIT", "FLOW", "RADIAL"):
        assert arch in SCENE_SYSTEM_PROMPT, f"missing {arch} in system prompt"


def test_development_rule_in_system_prompt():
    from kadrfarm.director.prompts import SCENE_SYSTEM_PROMPT
    low = SCENE_SYSTEM_PROMPT.lower()
    assert "развитие" in low
    assert "минимум 2" in low
    assert "move" in low and "scale" in low and "rotate" in low


def test_has_development_events_helper():
    from kadrfarm.director.scene_director import _has_development_events
    from kadrfarm.llm.schemas import SceneCompositionPlan

    # только show → статичная
    plan_static = SceneCompositionPlan.model_validate({
        "scene_id": "s", "title": "t",
        "shots": [{
            "shot_id": "sh", "duration_ms": 3000,
            "composition": {"objects": [
                {"kind": "text", "role": "headline", "object_id": "h",
                 "content": {"text": "t"}, "x": 100, "y": 60, "width": 1720,
                 "font_size": 72, "color": "#eef4ff"}
            ]},
            "speech_anchors": [],
            "events": [
                {"event_id": "e1", "action": "show", "target_object_id": "h",
                 "start_ms": 0, "duration_ms": 500, "params": {}},
            ],
        }],
    })
    assert _has_development_events(plan_static) is False

    # есть move → развивается
    plan_dev = SceneCompositionPlan.model_validate({
        "scene_id": "s", "title": "t",
        "shots": [{
            "shot_id": "sh", "duration_ms": 6000,
            "composition": {"objects": [
                {"kind": "text", "role": "headline", "object_id": "h",
                 "content": {"text": "t"}, "x": 100, "y": 60, "width": 1720,
                 "font_size": 72, "color": "#eef4ff"}
            ]},
            "speech_anchors": [],
            "events": [
                {"event_id": "e1", "action": "show", "target_object_id": "h",
                 "start_ms": 0, "duration_ms": 500, "params": {}},
                {"event_id": "e2", "action": "scale", "target_object_id": "h",
                 "start_ms": 3000, "duration_ms": 800, "params": {"from": 1.0, "to": 1.2}},
            ],
        }],
    })
    assert _has_development_events(plan_dev) is True


def test_coerce_normalizes_archetype():
    from kadrfarm.director.global_director import _coerce_storyboard
    data = {
        "title": "T",
        "scenes": [{
            "scene_id": "s_001", "title": "t", "goal": "g",
            "archetype": "fullscreen",  # lowercase
        }],
    }
    out = _coerce_storyboard(data, 1)
    assert out["scenes"][0]["archetype"] == "FULLSCREEN"

    data["scenes"][0]["archetype"] = "weird_unknown"
    out = _coerce_storyboard(data, 1)
    assert out["scenes"][0]["archetype"] == "FULLSCREEN"