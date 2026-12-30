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

def test_all_multiword_captions_get_correct_reveal_behavior():
    """Narration is word-timed; secondary panel notes honor their own events."""
    from kadrfarm.llm.schemas import TextObject, TextContent

    captions = [
        TextObject(
            object_id="panel_note_left", kind="text",
            content=TextContent(text="История карт раньше"), role="caption",
            x=120, y=620, width=500, height=60, font_size=30,
        ),
        TextObject(
            object_id="panel_note_right", kind="text",
            content=TextContent(text="Нашлось в почте и снимках"), role="caption",
            x=720, y=620, width=700, height=60, font_size=30,
        ),
        TextObject(
            object_id="caption", kind="text",
            content=TextContent(text="Раньше ничего не находилось теперь появились результаты"),
            role="caption", x=120, y=840, width=1680, height=120, font_size=44,
        ),
    ]
    events = [
        Event(event_id=f"show_{obj.object_id}", action="show",
              target_object_id=obj.object_id,
              start_ms=(7000 if obj.object_id == "panel_note_right" else 500),
              duration_ms=300)
        for obj in captions
    ]
    shot = Shot(
        shot_id="shot_001", duration_ms=8000,
        composition=Composition(objects=captions), events=events,
        narration_text="Раньше ничего не находилось теперь появились результаты",
    )
    plan = SceneCompositionPlan(scene_id="s_multi_caption", title="Сравнение", shots=[shot])

    html = build_composition_html(plan)
    # The main narration caption receives word-by-word selectors.
    assert "#shot-0 [data-obj='caption'] [data-word-index='0']" in html
    # Secondary captions are compact labels (not padded narration cards) and
    # reveal as one object at their own event time.
    assert 'class="kf-text secondary-caption" data-obj="panel_note_left" data-kf-fit="width"' in html
    assert 'class="kf-text secondary-caption" data-obj="panel_note_right" data-kf-fit="width"' in html
    assert 'gsap.fromTo("#shot-0 [data-obj=\'panel_note_right\']", {opacity:0, y:24}' in html
    assert '}, 7.000);' in html
    assert 'data-word-index="0">История' not in html
    # Main narration still uses word-by-word reveal; browser fit runs before GSAP.
    assert 'data-word-index="0">Раньше' in html
    assert 'function kfFitTextToWidth()' in html
    assert "document.querySelectorAll('[data-kf-fit=\"width\"]')" in html
