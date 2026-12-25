from kadrfarm.llm.schemas import ShapeObject, TextObject, TextContent
from kadrfarm.render.hyperframes import _render_ui, _text_div


def test_sound_bubble():
    obj = ShapeObject(
        object_id="s1", shape_type="ui", ui_kind="sound_bubble",
        x=100, y=100, width=280, height=120,
        label="БАХ!", color="#ffdd55",
    )
    html = _render_ui(obj)
    assert "kf-ui-sound" in html
    assert "БАХ!" in html
    assert "#ffdd55" in html


def test_sound_bubble_default():
    obj = ShapeObject(
        object_id="s1", shape_type="ui", ui_kind="sound_bubble",
        x=100, y=100, width=240, height=100,
    )
    html = _render_ui(obj)
    assert "kf-ui-sound" in html
    assert "БАХ!" in html


def test_panel_frame():
    obj = ShapeObject(
        object_id="p1", shape_type="ui", ui_kind="panel_frame",
        x=100, y=100, width=600, height=400,
        label="Экономический пузырь", subtitle="Рынок перегрет",
    )
    html = _render_ui(obj)
    assert "kf-ui-panel-frame" in html
    assert "Экономический пузырь" in html
    assert "Рынок перегрет" in html


def test_character_neutral():
    obj = ShapeObject(
        object_id="c1", shape_type="ui", ui_kind="character",
        x=800, y=400, width=200, height=240,
        emotion="neutral",
    )
    html = _render_ui(obj)
    assert "kf-ui-character" in html
    assert "<svg" in html
    assert "<circle" in html
    assert "<rect" in html


def test_character_emotions():
    for emotion in ("neutral", "happy", "surprised", "worried", "scared"):
        obj = ShapeObject(
            object_id="c1", shape_type="ui", ui_kind="character",
            x=100, y=100, width=200, height=240,
            emotion=emotion,
            label=f"test_{emotion}",
        )
        html = _render_ui(obj)
        assert "kf-ui-character" in html
        assert f"test_{emotion}" in html


def test_character_with_label():
    obj = ShapeObject(
        object_id="c1", shape_type="ui", ui_kind="character",
        x=100, y=100, width=200, height=240,
        emotion="surprised",
        label="Пользователь",
    )
    html = _render_ui(obj)
    assert "character-label" in html
    assert "Пользователь" in html


def test_kinetic_text():
    obj = TextObject(
        object_id="k1", kind="text",
        content=TextContent(text="НЕЕЕТ!"),
        role="kinetic",
        x=200, y=400, width=1500, height=200,
        font_size=120, color="#ffdd55",
    )
    html = _text_div(obj)
    assert "kf-text kinetic" in html
    assert "НЕЕЕТ!" in html


def test_kinetic_schema_accepts():
    obj = TextObject(
        object_id="k1", kind="text",
        content=TextContent(text="ВОТ ЭТО ДА!"),
        role="kinetic",
        x=200, y=400, width=1500, height=200,
    )
    assert obj.role == "kinetic"


def test_new_uikinds_schema():
    for kind in ("sound_bubble", "panel_frame", "character"):
        obj = ShapeObject(
            object_id="x", shape_type="ui",
            ui_kind=kind, x=0, y=0, width=200, height=200,
        )
        assert obj.ui_kind == kind


def test_character_emotion_values():
    for em in ("neutral", "happy", "surprised", "worried", "scared"):
        obj = ShapeObject(
            object_id="c", shape_type="ui",
            ui_kind="character", emotion=em,
            x=0, y=0, width=200, height=200,
        )
        assert obj.emotion == em