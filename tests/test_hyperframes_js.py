import re
from kadrfarm.llm.schemas import (
    SceneCompositionPlan, Shot, Composition, Event, ShapeObject,
)
from kadrfarm.render.hyperframes import build_composition_html


def _make_plan_with_move():
    """Минимальный план с move-событием — именно то, что давало JS SyntaxError.
    ВАЖНО: events живут на shot (shot.events), НЕ на composition.events.
    """
    obj = ShapeObject(
        object_id="sphere", kind="shape", shape_type="circle",
        x=900, y=400, width=120, height=120, color="#4aa8ff",
    )
    ev = Event(
        event_id="e1", action="move", target_object_id="sphere",
        start_ms=1000, duration_ms=1500,
        params={"from": [0.52, 0.5], "to": [0.55, 0.45]},
    )
    shot = Shot(
        shot_id="shot_001", duration_ms=5000,
        composition=Composition(objects=[obj]),
        narration_text="тест",
        events=[ev],
    )
    return SceneCompositionPlan(scene_id="s_001", title="тест", shots=[shot])


def test_move_gsap_has_quoted_px():
    """Регрессия: move генерирует {x:"58px", y:"-54px"}, не {x:58px}."""
    html = build_composition_html(_make_plan_with_move())
    # 1. Ни одного unquoted px
    bad = re.findall(r'[xy]:\s*-?\d+px', html)
    assert not bad, f"unquoted px в GSAP (JS SyntaxError): {bad}"
    # 2. Move-событие реально попало в HTML — в кавычках
    quoted = re.findall(r'[xy]:\s*"-?\d+px"', html)
    assert quoted, "move-событие не попало в HTML — проверь, что events на shot.events"
    # 3. Дополнительно: значение совпадает с ожидаемым
    # from=[0.52,0.5], to=[0.55,0.45]: dx=(0.55-0.52)*1920=58, dy=(0.45-0.5)*1080=-54
    assert '"58px"' in html, f"ожидали x:\"58px\", получено: {quoted}"
    assert '"-54px"' in html, f"ожидали y:\"-54px\", получено: {quoted}"