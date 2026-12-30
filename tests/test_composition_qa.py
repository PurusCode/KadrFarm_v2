from kadrfarm.llm.schemas import SceneCompositionPlan
from kadrfarm.render.composition_qa import inspect_composition, resolve_sketch_conflicts


def _plan(objects):
    return SceneCompositionPlan.model_validate({
        "scene_id": "s_001", "title": "Test",
        "shots": [{"shot_id": "shot_001", "duration_ms": 6000,
                   "composition": {"objects": objects}}],
    })


def test_detects_large_shape_overlap():
    plan = _plan([
        {"kind": "shape", "object_id": "phone", "shape_type": "ui", "ui_kind": "phone",
         "x": 300, "y": 200, "width": 500, "height": 700},
        {"kind": "shape", "object_id": "calendar", "shape_type": "ui", "ui_kind": "calendar",
         "x": 550, "y": 350, "width": 500, "height": 420},
    ])
    report = inspect_composition(plan)
    assert report["status"] == "WARN"
    assert any(i["code"] == "shape_shape_overlap" for i in report["issues"])


def test_nested_ui_inside_container_is_not_reported_as_collision():
    plan = _plan([
        {"kind": "shape", "object_id": "phone", "shape_type": "ui", "ui_kind": "phone",
         "x": 300, "y": 100, "width": 500, "height": 800},
        {"kind": "shape", "object_id": "screen", "shape_type": "ui", "ui_kind": "card",
         "x": 350, "y": 200, "width": 400, "height": 500},
    ])
    report = inspect_composition(plan)
    assert not any(i["code"] == "shape_shape_overlap" for i in report["issues"])


def test_mermaid_suppressed_when_native_objects_fill_reserved_area():
    plan = _plan([
        {"kind": "shape", "object_id": "native_card", "shape_type": "ui", "ui_kind": "card",
         "x": 500, "y": 250, "width": 700, "height": 400},
    ])
    plan.layout_contract = {"zones": {"sketch": {"x": 450, "y": 225, "width": 930, "height": 425}}}
    plan.render_sketch = True
    conflicts = resolve_sketch_conflicts(plan)
    assert conflicts == ["native_card"]
    assert plan.render_sketch is False


def test_detects_character_covering_native_ui_object():
    plan = _plan([
        {"kind": "shape", "object_id": "calendar", "shape_type": "ui", "ui_kind": "calendar",
         "x": 1350, "y": 330, "width": 420, "height": 430},
    ])
    report = inspect_composition(
        plan, peeps=[{"id": "guide", "x": 0.82, "y": 0.55}]
    )
    assert any(i["code"] == "peep_shape_overlap" for i in report["issues"])


def test_large_primitive_backplate_does_not_report_intentional_children():
    plan = _plan([
        {"kind": "primitive", "object_id": "left_box", "primitive_type": "rect",
         "x": 180, "y": 310, "width": 700, "height": 280,
         "fill": "#050a15", "stroke": "#f2eadb", "stroke_width": 3},
        {"kind": "primitive", "object_id": "empty_row_1", "primitive_type": "rect",
         "x": 210, "y": 372, "width": 420, "height": 46, "fill": "#f2eadb"},
        {"kind": "primitive", "object_id": "empty_row_2", "primitive_type": "rect",
         "x": 210, "y": 428, "width": 420, "height": 46, "fill": "#f2eadb"},
        {"kind": "primitive", "object_id": "empty_row_3", "primitive_type": "rect",
         "x": 210, "y": 484, "width": 420, "height": 46, "fill": "#f2eadb"},
        {"kind": "shape", "object_id": "cross_empty", "shape_type": "ui",
         "ui_kind": "icon", "x": 660, "y": 380, "width": 190, "height": 170,
         "label": "Не найдено"},
    ])
    report = inspect_composition(plan)
    assert not any(i["code"] == "shape_shape_overlap" for i in report["issues"])


def test_backplate_does_not_hide_real_child_overlap():
    plan = _plan([
        {"kind": "primitive", "object_id": "backplate", "primitive_type": "rect",
         "x": 100, "y": 100, "width": 700, "height": 500, "fill": "#050a15"},
        {"kind": "primitive", "object_id": "row_a", "primitive_type": "rect",
         "x": 150, "y": 180, "width": 300, "height": 100, "fill": "#f2eadb"},
        {"kind": "primitive", "object_id": "row_b", "primitive_type": "rect",
         "x": 280, "y": 210, "width": 300, "height": 100, "fill": "#f2eadb"},
        {"kind": "primitive", "object_id": "row_c", "primitive_type": "rect",
         "x": 150, "y": 370, "width": 300, "height": 100, "fill": "#f2eadb"},
    ])
    report = inspect_composition(plan)
    assert any(
        i["code"] == "shape_shape_overlap" and set(i["object_ids"]) == {"row_a", "row_b"}
        for i in report["issues"]
    )


def test_small_supplementary_icon_does_not_suppress_mermaid():
    plan = _plan([
        {"kind": "shape", "object_id": "check_1", "shape_type": "ui", "ui_kind": "icon",
         "x": 520, "y": 340, "width": 100, "height": 100, "icon": "check"},
        {"kind": "shape", "object_id": "check_2", "shape_type": "ui", "ui_kind": "icon",
         "x": 820, "y": 340, "width": 100, "height": 100, "icon": "check"},
    ])
    plan.layout_contract = {"zones": {"sketch": {"x": 450, "y": 305, "width": 930, "height": 345}}}
    plan.render_sketch = True
    assert resolve_sketch_conflicts(plan) == []
    assert plan.render_sketch is True


def test_large_native_card_still_suppresses_mermaid():
    plan = _plan([
        {"kind": "shape", "object_id": "native_card", "shape_type": "ui", "ui_kind": "card",
         "x": 500, "y": 330, "width": 700, "height": 300},
    ])
    plan.layout_contract = {"zones": {"sketch": {"x": 450, "y": 305, "width": 930, "height": 345}}}
    plan.render_sketch = True
    conflicts = resolve_sketch_conflicts(plan)
    assert conflicts == ["native_card"]
    assert plan.render_sketch is False
