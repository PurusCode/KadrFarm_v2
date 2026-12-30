from kadrfarm.llm.schemas import StoryboardScene
from kadrfarm.render.visual_layout import build_layout_contract, normalize_peeps_for_layout


def _scene(mode):
    return StoryboardScene(
        scene_id="s_001", title="Test", goal="Test", visual_mode=mode,
        sketch={"layout": "flow", "nodes": [], "edges": []},
    )


def test_flow_layout_has_named_areas_and_safe_margins():
    contract = build_layout_contract(_scene("flow"), sketch_active=True, peeps_active=False)
    zones = contract["zones"]
    assert {"title", "caption", "main_visual", "sketch", "safe_frame"} <= set(zones)
    assert zones["main_visual"] == zones["sketch"]
    assert zones["main_visual"]["x"] > zones["title"]["x"]
    assert zones["main_visual"]["y"] + zones["main_visual"]["height"] < zones["caption"]["y"]


def test_layout_reserves_right_guide_rail_for_character():
    scene = _scene("product_ui")
    base = build_layout_contract(scene, peeps_active=False)
    with_guide = build_layout_contract(scene, peeps_active=True)
    assert "guide" in with_guide["zones"]
    assert with_guide["zones"]["main_visual"]["width"] < base["zones"]["main_visual"]["width"]


def test_comparison_scene_omits_peeps():
    scene = _scene("comparison")
    contract = build_layout_contract(scene, peeps_active=True)
    result = normalize_peeps_for_layout(
        scene, contract, [{"id": "guide", "seed": "KadrGuide", "x": 0.8, "y": 0.7}]
    )
    assert result == []


def test_peeps_center_is_normalized_to_reserved_guide_zone():
    scene = _scene("hero")
    contract = build_layout_contract(scene, peeps_active=True)
    result = normalize_peeps_for_layout(
        scene, contract, [{"id": "guide", "seed": "KadrGuide", "x": 0.1, "y": 0.1}]
    )
    guide = contract["zones"]["guide"]
    assert result[0]["x"] == round((guide["x"] + guide["width"] / 2) / 1920, 4)
    assert result[0]["y"] == round((guide["y"] + guide["height"] / 2) / 1080, 4)


def test_flow_layout_reserves_large_diagram_below_query_bar():
    contract = build_layout_contract(_scene("flow"), sketch_active=True)
    zones = contract["zones"]
    zone = zones["sketch"]
    query = zones["query_bar"]
    assert zone == zones["main_visual"]
    assert zone["x"] == 170
    assert zone["width"] == 1580
    assert zone["y"] == 315
    assert zone["height"] == 440
    assert query["y"] + query["height"] < zone["y"]
    assert "support_left" not in zones and "support_right" not in zones


def test_native_flow_without_sketch_keeps_legacy_zones():
    scene = StoryboardScene(scene_id="s_002", title="Native flow", goal="Steps", visual_mode="flow")
    zones = build_layout_contract(scene, sketch_active=False)["zones"]
    assert zones["main_visual"]["x"] == 450
    assert "query_bar" not in zones


def test_comparison_panel_notes_reflow_into_their_own_panels():
    from kadrfarm.llm.schemas import SceneCompositionPlan
    from kadrfarm.render.visual_layout import reflow_comparison_panel_notes
    from kadrfarm.render.composition_qa import inspect_composition

    plan = SceneCompositionPlan.model_validate({
        "scene_id": "s_010", "title": "Сравнение", "visual_mode": "comparison",
        "layout_contract": {"mode": "comparison", "zones": {}},
        "shots": [{
            "shot_id": "shot_001", "duration_ms": 6000,
            "composition": {"objects": [
                {"kind": "shape", "object_id": "panel_left", "shape_type": "ui",
                 "ui_kind": "panel_frame", "x": 140, "y": 220, "width": 780, "height": 500},
                {"kind": "shape", "object_id": "panel_right", "shape_type": "ui",
                 "ui_kind": "panel_frame", "x": 1000, "y": 220, "width": 780, "height": 500},
                {"kind": "primitive", "object_id": "left_box", "primitive_type": "rect",
                 "x": 180, "y": 310, "width": 700, "height": 280, "fill": "#050a15"},
                {"kind": "primitive", "object_id": "empty_row_1", "primitive_type": "rect",
                 "x": 210, "y": 372, "width": 420, "height": 46, "fill": "#f2eadb"},
                {"kind": "primitive", "object_id": "empty_row_2", "primitive_type": "rect",
                 "x": 210, "y": 428, "width": 420, "height": 46, "fill": "#f2eadb"},
                {"kind": "primitive", "object_id": "empty_row_3", "primitive_type": "rect",
                 "x": 210, "y": 484, "width": 420, "height": 46, "fill": "#f2eadb"},
                {"kind": "text", "object_id": "text_left_head", "role": "caption",
                 "content": {"text": "История карт"}, "x": 210, "y": 740,
                 "width": 400, "height": 40, "font_size": 30, "color": "#eef4ff"},
                {"kind": "text", "object_id": "text_right_note", "role": "caption",
                 "content": {"text": "Нашлось и в почте, и в снимках"},
                 "x": 1040, "y": 740, "width": 700, "height": 40,
                 "font_size": 28, "color": "#eef4ff"},
                {"kind": "shape", "object_id": "badge_old", "shape_type": "ui",
                 "ui_kind": "badge", "label": "Часть умений была и раньше",
                 "x": 470, "y": 742, "width": 980, "height": 72},
                {"kind": "text", "object_id": "caption", "role": "caption",
                 "content": {"text": "Общий вывод"}, "x": 120, "y": 840,
                 "width": 1680, "height": 100, "font_size": 44},
            ]},
            "events": [],
        }],
    })
    repairs = reflow_comparison_panel_notes(plan)
    assert {r["object_id"] for r in repairs} == {"text_left_head", "text_right_note"}
    objs = {o.object_id: o for o in plan.shots[0].composition.objects}
    assert objs["text_left_head"].y < 720
    assert objs["text_right_note"].y < 720
    report = inspect_composition(plan)
    assert report["status"] == "PASS", report["issues"]
