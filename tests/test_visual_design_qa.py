from kadrfarm.llm.schemas import SceneCompositionPlan, StoryboardScene
from kadrfarm.render.visual_layout import build_layout_contract
from kadrfarm.render.visual_design_qa import inspect_visual_design


def _base_objects():
    return [
        {"kind": "text", "object_id": "headline", "role": "headline",
         "content": {"text": "Главная мысль"}, "x": 100, "y": 70,
         "width": 1700, "height": 100, "font_size": 64},
        {"kind": "text", "object_id": "caption", "role": "caption",
         "content": {"text": "Короткое объяснение"}, "x": 120, "y": 850,
         "width": 1680, "height": 100, "font_size": 42},
    ]


def test_design_qa_passes_wide_clean_flow_sketch():
    scene = StoryboardScene(
        scene_id="s_009", title="Цепочка", goal="Показать процесс", visual_mode="flow",
        sketch={"layout": "flow", "nodes": [
            {"id": "a", "label": "Photos"}, {"id": "b", "label": "Notes"},
            {"id": "c", "label": "Files"},
        ], "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "c"}]},
    )
    objects = _base_objects() + [
        {"kind": "shape", "object_id": "search", "shape_type": "ui",
         "ui_kind": "search_bar", "label": "Найти", "x": 400, "y": 190,
         "width": 1000, "height": 95},
    ]
    plan = SceneCompositionPlan.model_validate({
        "scene_id": "s_009", "title": "Цепочка", "visual_mode": "flow",
        "render_sketch": True,
        "layout_contract": build_layout_contract(scene, sketch_active=True),
        "shots": [{"shot_id": "shot_001", "duration_ms": 6000,
                   "composition": {"objects": objects}}],
    })
    report = inspect_visual_design(plan, scene)
    assert report["status"] == "PASS", report["issues"]


def test_design_qa_warns_when_native_object_covers_sketch_zone():
    scene = StoryboardScene(
        scene_id="s_009", title="Цепочка", goal="Показать процесс", visual_mode="flow",
        sketch={"layout": "flow", "nodes": [
            {"id": "a", "label": "A"}, {"id": "b", "label": "B"},
        ], "edges": [{"from": "a", "to": "b"}]},
    )
    objects = _base_objects() + [
        {"kind": "shape", "object_id": "intruder", "shape_type": "ui",
         "ui_kind": "card", "label": "Лишняя карточка", "x": 500, "y": 400,
         "width": 500, "height": 250},
    ]
    plan = SceneCompositionPlan.model_validate({
        "scene_id": "s_009", "title": "Цепочка", "visual_mode": "flow",
        "render_sketch": True,
        "layout_contract": build_layout_contract(scene, sketch_active=True),
        "shots": [{"shot_id": "shot_001", "duration_ms": 6000,
                   "composition": {"objects": objects}}],
    })
    report = inspect_visual_design(plan, scene)
    assert report["status"] == "WARN"
    assert any(issue["code"] == "sketch_zone_overlays" for issue in report["issues"])


def test_design_qa_fails_comparison_with_missing_panel():
    scene = StoryboardScene(
        scene_id="s_010", title="Сравнение", goal="Сравнить", visual_mode="comparison",
    )
    objects = _base_objects() + [
        {"kind": "shape", "object_id": "panel_left", "shape_type": "ui",
         "ui_kind": "panel_frame", "label": "Раньше", "x": 120, "y": 220,
         "width": 760, "height": 500},
        {"kind": "shape", "object_id": "panel_right", "shape_type": "ui",
         "ui_kind": "panel_frame", "label": "Теперь", "x": 1040, "y": 220,
         "width": 760, "height": 500},
        {"kind": "shape", "object_id": "left_content", "shape_type": "ui",
         "ui_kind": "card", "label": "Нет результатов", "x": 200, "y": 350,
         "width": 500, "height": 200},
    ]
    plan = SceneCompositionPlan.model_validate({
        "scene_id": "s_010", "title": "Сравнение", "visual_mode": "comparison",
        "layout_contract": build_layout_contract(scene),
        "shots": [{"shot_id": "shot_001", "duration_ms": 6000,
                   "composition": {"objects": objects}}],
    })
    report = inspect_visual_design(plan, scene)
    assert report["status"] == "WARN"
    assert any(issue["code"] == "comparison_panel_empty" for issue in report["issues"])


def test_design_qa_fails_when_main_visual_is_absent():
    scene = StoryboardScene(
        scene_id="s_001", title="Обложка", goal="Хук", visual_mode="hero",
    )
    plan = SceneCompositionPlan.model_validate({
        "scene_id": "s_001", "title": "Обложка", "visual_mode": "hero",
        "layout_contract": build_layout_contract(scene),
        "shots": [{"shot_id": "shot_001", "duration_ms": 6000,
                   "composition": {"objects": _base_objects()}}],
    })
    report = inspect_visual_design(plan, scene)
    assert report["status"] == "WARN"
    assert any(issue["code"] == "main_visual_underweight" for issue in report["issues"])


def test_design_qa_handles_malformed_font_size_without_crashing():
    scene = StoryboardScene(
        scene_id="s_001", title="Обложка", goal="Хук", visual_mode="hero",
    )
    plan = {
        "scene_id": "s_001",
        "visual_mode": "hero",
        "layout_contract": build_layout_contract(scene),
        "shots": [{"composition": {"objects": [
            {"kind": "text", "object_id": "headline", "role": "headline",
             "content": {"text": "Главная мысль"}, "x": 100, "y": 70,
             "width": 1700, "height": 100, "font_size": "large"},
            {"kind": "text", "object_id": "caption", "role": "caption",
             "content": {"text": "Короткое объяснение"}, "x": 120, "y": 850,
             "width": 1680, "height": 100, "font_size": 42},
            {"kind": "shape", "object_id": "hero_visual", "shape_type": "ui",
             "ui_kind": "phone", "x": 700, "y": 280, "width": 500, "height": 600},
        ]}}],
    }
    report = inspect_visual_design(plan, scene)
    assert report["status"] == "WARN"
    assert any(issue["code"] == "headline_too_small" for issue in report["issues"])

