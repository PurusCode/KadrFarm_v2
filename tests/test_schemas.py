import pytest
from pydantic import ValidationError
from kadrfarm.llm.schemas import (
    SceneCompositionPlan, ShapeObject, TextObject, TextContent, Event, SpeechAnchor,
)


def _base_plan_dict():
    return {
        "scene_id": "s_001",
        "title": "t",
        "shots": [{
            "shot_id": "shot_1",
            "duration_ms": 4000,
            "composition": {"objects": []},
            "speech_anchors": [],
            "events": [],
        }],
    }


def test_connector_requires_both_ends():
    with pytest.raises(ValidationError):
        ShapeObject(object_id="c1", shape_type="arrow", start_object_id="a", end_object_id=None)


def test_connector_ok():
    ShapeObject(object_id="c1", shape_type="arrow", start_object_id="a", end_object_id="b")


def test_move_no_params():
    with pytest.raises(ValidationError):
        Event(event_id="e1", action="move", target_object_id="a", params={"target_size": 100})


def test_move_ok():
    Event(event_id="e1", action="move", target_object_id="a", params={})


def test_numeric_text_requires_source():
    with pytest.raises(ValidationError):
        TextContent(text="Баланс >= 100")
    TextContent(text="Баланс >= 100", source_refs=["src:balance"])
    TextContent(text="Баланс >= 100", text_source_ref="src:balance")


def test_plain_text_no_source():
    TextContent(text="Просто текст")


def test_speech_anchor_range_matches_text():
    with pytest.raises(ValidationError):
        SpeechAnchor(anchor_id="a", text_excerpt="привет", start_ms=0, end_ms=5000)
    SpeechAnchor(anchor_id="a", text_excerpt="привет мир, это тест", start_ms=0, end_ms=1500)


def test_full_plan_validates():
    d = _base_plan_dict()
    SceneCompositionPlan.model_validate(d)