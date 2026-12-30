from kadrfarm.llm.schemas import (
    Composition, SceneCompositionPlan, Shot, TextContent, TextObject, ShapeObject,
)
from kadrfarm.render.text_fit import (
    available_width_for_role, estimate_single_line_width, fit_text_objects,
)
from kadrfarm.render.visual_design_qa import inspect_visual_design
from kadrfarm.render.visual_layout import build_layout_contract
from kadrfarm.llm.schemas import StoryboardScene


def _plan_with_kinetic():
    objects = [
        TextObject(
            object_id="headline", kind="text", role="headline",
            content=TextContent(text="Стало ли лучше?"),
            x=100, y=80, width=1720, height=100, font_size=72,
        ),
        TextObject(
            object_id="kinetic", kind="text", role="kinetic",
            content=TextContent(text="Разберёмся!"),
            x=1240, y=200, width=580, height=100, font_size=96,
        ),
        TextObject(
            object_id="caption", kind="text", role="caption",
            content=TextContent(text="Это длинная фраза диктора, которую нужно показывать несколькими строками."),
            x=120, y=840, width=1680, height=120, font_size=44,
        ),
        ShapeObject(
            object_id="hero_phone", kind="shape", shape_type="ui", ui_kind="phone",
            x=760, y=240, width=380, height=600, color="#3677a8",
        ),
    ]
    return SceneCompositionPlan(
        scene_id="s_text_fit", title="Стало ли лучше?", visual_mode="hero",
        shots=[Shot(
            shot_id="shot_001", duration_ms=8000,
            composition=Composition(objects=objects),
            narration_text="Это длинная фраза диктора, которую нужно показывать несколькими строками.",
        )],
    )


def test_kinetic_text_is_shrunk_to_fit_its_box_and_audited():
    plan = _plan_with_kinetic()
    kinetic = next(o for o in plan.shots[0].composition.objects if o.object_id == "kinetic")
    original_size = kinetic.font_size

    report = fit_text_objects(plan)

    assert report["status"] == "PASS"
    assert len(report["repairs"]) == 1
    assert kinetic.font_size < original_size
    assert kinetic.font_size >= 44
    assert estimate_single_line_width("Разберёмся!", kinetic.font_size, "kinetic") <= available_width_for_role(580, "kinetic")
    assert "kinetic" in (plan.notes or "")


def test_main_narration_caption_is_not_forced_into_one_line():
    plan = _plan_with_kinetic()
    caption = next(o for o in plan.shots[0].composition.objects if o.object_id == "caption")
    old_size = caption.font_size

    fit_text_objects(plan)

    assert caption.font_size == old_size


def test_design_qa_detects_unfitted_kinetic_overflow():
    plan = _plan_with_kinetic()
    scene = StoryboardScene(
        scene_id="s_text_fit", title="Стало ли лучше?", goal="Показать обновление",
        visual_mode="hero",
    )
    plan.layout_contract = build_layout_contract(scene)

    report = inspect_visual_design(plan, scene)

    assert report["status"] == "WARN"
    assert any(issue["code"] == "text_width_overflow" for issue in report["issues"])


def test_design_qa_passes_after_deterministic_text_fit():
    plan = _plan_with_kinetic()
    scene = StoryboardScene(
        scene_id="s_text_fit", title="Стало ли лучше?", goal="Показать обновление",
        visual_mode="hero",
    )
    plan.layout_contract = build_layout_contract(scene)
    fit_text_objects(plan)

    report = inspect_visual_design(plan, scene)

    assert report["status"] == "PASS", report["issues"]
