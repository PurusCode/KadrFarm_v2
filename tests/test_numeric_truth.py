import pytest
from pydantic import ValidationError

from kadrfarm.llm.schemas import TextContent, ShapeObject, SceneCompositionPlan, StyleBible
from kadrfarm.numeric_evidence import contains_quantitative_claim
from kadrfarm.pipeline import _strip_fabricated_plan
from kadrfarm.render.hyperframes import _ui_progress, _ui_gauge, _ui_chart_bars, _ui_chart_line, _ui_stat_card


@pytest.mark.parametrize("text", ["iOS 27.3", "Windows 11", "GPT-5.2", "iPhone 16 Pro"])
def test_product_versions_are_identifiers_not_numeric_claims(text):
    assert not contains_quantitative_claim(text)


@pytest.mark.parametrize("text", ["75%", "90 градусов", "за 12 секунд", "в три раза", "полчаса"] )
def test_quantitative_claims_require_evidence(text):
    assert contains_quantitative_claim(text)


def test_text_content_allows_product_version_without_statistic_source():
    assert TextContent(text="Поддерживается в iOS 27.3")


def test_text_content_rejects_unsupported_percentage():
    with pytest.raises(ValidationError):
        TextContent(text="Поддержка выросла до 75%")


def test_quantitative_ui_value_must_be_in_0_1_range():
    with pytest.raises(ValidationError):
        ShapeObject(object_id="g", shape_type="ui", ui_kind="gauge", value=1.5)


def test_renderers_do_not_invent_numeric_defaults():
    base = dict(object_id="x", shape_type="ui", x=10, y=10, width=300, height=180)
    indeterminate = _ui_progress(ShapeObject(ui_kind="progress", **base))
    assert "progress-indeterminate" in indeterminate
    assert "width:0%" not in indeterminate
    assert "100%" not in indeterminate
    assert "gauge-value" not in _ui_gauge(ShapeObject(ui_kind="gauge", **base))
    bars = _ui_chart_bars(ShapeObject(ui_kind="chart_bars", **base))
    assert "Нет подтверждённых данных" in bars and 'class="bar"' not in bars
    zero_bar = _ui_chart_bars(ShapeObject(ui_kind="chart_bars", values=[0.0, 0.5], **base))
    assert "height:0%" in zero_bar
    line = _ui_chart_line(ShapeObject(ui_kind="chart_line", **base))
    assert "Нет подтверждённых данных" in line and "<circle" not in line
    stat = _ui_stat_card(ShapeObject(ui_kind="stat_card", **base))
    assert "stat-value" not in stat and ">0<" not in stat


def test_unsupported_numeric_ui_is_removed_not_replaced_with_zero():
    plan = SceneCompositionPlan.model_validate({
        "scene_id": "s_001", "title": "test", "style_bible": StyleBible(),
        "shots": [{"shot_id": "shot_001", "duration_ms": 5000,
                   "composition": {"objects": [{"kind": "shape", "object_id": "g",
                     "shape_type": "ui", "ui_kind": "gauge", "value": 0.78,
                     "label": "78%"}]}}],
    })
    assert _strip_fabricated_plan(plan, set()) == 1
    obj = plan.shots[0].composition.objects[0]
    assert obj.value is None
    assert obj.label is None
    assert obj.value != 0.0


def test_product_version_label_is_not_stripped_from_quantitative_ui():
    plan = SceneCompositionPlan.model_validate({
        "scene_id": "s_001", "title": "test",
        "shots": [{"shot_id": "shot_001", "duration_ms": 5000,
                   "composition": {"objects": [{"kind": "shape", "object_id": "g",
                     "shape_type": "ui", "ui_kind": "stat_card", "label": "iOS 27.3"}]}}],
    })
    _strip_fabricated_plan(plan, set())
    assert plan.shots[0].composition.objects[0].label == "iOS 27.3"
