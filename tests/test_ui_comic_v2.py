from kadrfarm.llm.schemas import (
    StyleBible, Storyboard, StoryboardScene, ShapeObject,
)
from kadrfarm.render.hyperframes import _render_ui, _UI_RENDERERS, _is_bg_rect


def _sb_scene():
    return StoryboardScene(
        scene_id="s_001", title="t", goal="g",
        narration="test", key_points=[], visual_hint=""
    )


def test_style_bible_defaults():
    sb = StyleBible()
    assert sb.style_profile == "editorial_tech_comic"
    assert sb.palette["ink"] == "#050a15"
    assert sb.palette["paper"] == "#f2eadb"
    assert sb.character_id == "guide"


def test_storyboard_default_style_bible():
    sb = Storyboard(title="Test", scenes=[_sb_scene()])
    assert sb.style_bible.style_profile == "editorial_tech_comic"


def test_storyboard_custom_style_bible():
    sb = Storyboard(
        title="Test",
        scenes=[_sb_scene()],
        style_bible=StyleBible(character_id="hero_1"),
    )
    assert sb.style_bible.character_id == "hero_1"


def test_speech_balloon():
    obj = ShapeObject(
        object_id="sb1", shape_type="ui", ui_kind="speech_balloon",
        x=200, y=200, width=500, height=120,
        label="Не могу помочь!",
    )
    html = _render_ui(obj)
    assert "kf-ui-speech-balloon" in html
    assert "Не могу помочь!" in html
    assert "sb-text" in html


def test_sfx_burst_renders():
    obj = ShapeObject(
        object_id="sfx1", shape_type="ui", ui_kind="sfx_burst",
        x=200, y=200, width=300, height=200,
        label="БАМ!", color="#ff5f56",
    )
    html = _render_ui(obj)
    assert "kf-ui-sfx-burst" in html
    assert "БАМ!" in html
    assert "<polygon" in html
    assert "#ff5f56" in html


def test_sfx_burst_defaults():
    obj = ShapeObject(
        object_id="sfx1", shape_type="ui", ui_kind="sfx_burst",
        x=200, y=200, width=300, height=200,
    )
    html = _render_ui(obj)
    assert "kf-ui-sfx-burst" in html
    assert "БАМ!" in html


def test_narration_box_label_only():
    obj = ShapeObject(
        object_id="nb1", shape_type="ui", ui_kind="narration_box",
        x=100, y=850, width=600, height=100,
        label="На следующий день",
    )
    html = _render_ui(obj)
    assert "kf-ui-narration-box" in html
    assert "На следующий день" in html
    assert "nb-label" in html
    assert "nb-subtitle" not in html


def test_narration_box_with_subtitle():
    obj = ShapeObject(
        object_id="nb1", shape_type="ui", ui_kind="narration_box",
        x=100, y=850, width=600, height=140,
        label="На следующий день",
        subtitle="События развиваются",
    )
    html = _render_ui(obj)
    assert "nb-label" in html
    assert "nb-subtitle" in html
    assert "События развиваются" in html


def test_speed_lines_default_diagonal():
    obj = ShapeObject(
        object_id="sl1", shape_type="ui", ui_kind="speed_lines",
        x=100, y=200, width=400, height=400,
    )
    html = _render_ui(obj)
    assert "kf-ui-speed-lines" in html
    assert "<line" in html
    assert "rotate(-30" in html


def test_speed_lines_horizontal():
    obj = ShapeObject(
        object_id="sl1", shape_type="ui", ui_kind="speed_lines",
        x=100, y=200, width=600, height=400,
        direction="horizontal",
    )
    html = _render_ui(obj)
    assert "kf-ui-speed-lines" in html
    assert "<line" in html
    assert "rotate(-30" not in html


def test_speed_lines_vertical():
    obj = ShapeObject(
        object_id="sl1", shape_type="ui", ui_kind="speed_lines",
        x=100, y=200, width=400, height=600,
        direction="vertical",
    )
    html = _render_ui(obj)
    assert "kf-ui-speed-lines" in html


def test_halftone_bg_renders():
    obj = ShapeObject(
        object_id="ht1", shape_type="ui", ui_kind="halftone_bg",
        x=0, y=0, width=1000, height=600,
        color="#329cff", value=0.6,
    )
    html = _render_ui(obj)
    assert "kf-ui-halftone-bg" in html
    assert "#329cff" in html
    assert "radial-gradient" in html


def test_halftone_bg_default_density():
    obj = ShapeObject(
        object_id="ht1", shape_type="ui", ui_kind="halftone_bg",
        x=0, y=0, width=1000, height=600,
    )
    html = _render_ui(obj)
    assert "kf-ui-halftone-bg" in html


def test_character_pose_pointing():
    obj = ShapeObject(
        object_id="c1", shape_type="ui", ui_kind="character",
        x=800, y=400, width=200, height=280,
        emotion="happy", pose="pointing",
    )
    html = _render_ui(obj)
    assert "kf-ui-character" in html
    assert 'x2="96"' in html


def test_character_pose_hands_up():
    obj = ShapeObject(
        object_id="c1", shape_type="ui", ui_kind="character",
        x=800, y=400, width=200, height=280,
        emotion="surprised", pose="hands_up",
    )
    html = _render_ui(obj)
    assert "kf-ui-character" in html
    assert 'cy="56"' in html


def test_character_pose_working():
    obj = ShapeObject(
        object_id="c1", shape_type="ui", ui_kind="character",
        x=800, y=400, width=200, height=280,
        emotion="thinking", pose="working",
    )
    html = _render_ui(obj)
    assert "kf-ui-character" in html
    assert 'y="120"' in html  # клавиатура


def test_character_pose_crossed():
    obj = ShapeObject(
        object_id="c1", shape_type="ui", ui_kind="character",
        x=800, y=400, width=200, height=280,
        emotion="worried", pose="crossed",
    )
    html = _render_ui(obj)
    assert "kf-ui-character" in html


def test_character_emotion_angry():
    obj = ShapeObject(
        object_id="c1", shape_type="ui", ui_kind="character",
        x=800, y=400, width=200, height=280,
        emotion="angry",
    )
    html = _render_ui(obj)
    assert "kf-ui-character" in html


def test_character_emotion_thinking():
    obj = ShapeObject(
        object_id="c1", shape_type="ui", ui_kind="character",
        x=800, y=400, width=200, height=280,
        emotion="thinking",
    )
    html = _render_ui(obj)
    assert "kf-ui-character" in html


def test_uirenderers_has_5_new():
    for k in ("speech_balloon", "sfx_burst", "narration_box",
              "speed_lines", "halftone_bg"):
        assert k in _UI_RENDERERS


def test_bg_rect_halftone():
    obj = ShapeObject(
        object_id="ht1", shape_type="ui", ui_kind="halftone_bg",
        x=0, y=0, width=1000, height=600,
    )
    assert _is_bg_rect(obj) is True


def test_bg_rect_speed_lines():
    obj = ShapeObject(
        object_id="sl1", shape_type="ui", ui_kind="speed_lines",
        x=100, y=200, width=400, height=400,
    )
    assert _is_bg_rect(obj) is True


def test_bg_rect_speech_balloon_false():
    obj = ShapeObject(
        object_id="sb1", shape_type="ui", ui_kind="speech_balloon",
        x=200, y=200, width=500, height=120,
    )
    assert _is_bg_rect(obj) is False