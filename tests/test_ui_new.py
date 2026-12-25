from kadrfarm.llm.schemas import ShapeObject
from kadrfarm.render.hyperframes import _render_ui


def test_browser_window_renders():
    obj = ShapeObject(
        object_id="b1", kind="shape", shape_type="ui",
        ui_kind="browser_window",
        x=200, y=200, width=1200, height=700,
        label="ChatGPT",
        subtitle="chat.openai.com",
        icon="🤖",
    )
    html = _render_ui(obj)
    assert "kf-ui-browser" in html
    assert "ChatGPT" in html
    assert "chat.openai.com" in html
    assert "🤖" in html
    assert "bw-addr" in html
    assert "bw-tab" in html


def test_browser_window_defaults():
    obj = ShapeObject(
        object_id="b1", kind="shape", shape_type="ui",
        ui_kind="browser_window",
        x=200, y=200, width=800, height=500,
    )
    html = _render_ui(obj)
    assert "kf-ui-browser" in html
    assert "example.com" in html


def test_video_editor_renders():
    obj = ShapeObject(
        object_id="v1", kind="shape", shape_type="ui",
        ui_kind="video_editor",
        x=300, y=200, width=1400, height=700,
        label="Ролик про SkyLive",
        subtitle="Размытие лиц",
        icon="👥",
        items=["Вступление", "Демо", "Финал"],
    )
    html = _render_ui(obj)
    assert "kf-ui-vedit" in html
    assert "Ролик про SkyLive" in html
    assert "👥" in html
    assert "Размытие лиц" in html
    assert "Вступление" in html
    assert "Демо" in html
    assert "Финал" in html
    assert "ve-timeline" in html
    assert "ve-clip" in html


def test_video_editor_defaults():
    obj = ShapeObject(
        object_id="v1", kind="shape", shape_type="ui",
        ui_kind="video_editor",
        x=300, y=200, width=1200, height=600,
    )
    html = _render_ui(obj)
    assert "kf-ui-vedit" in html
    assert "Клип 1" in html


def test_desktop_screen_renders():
    obj = ShapeObject(
        object_id="d1", kind="shape", shape_type="ui",
        ui_kind="desktop_screen",
        x=100, y=100, width=1600, height=800,
        label="Поиск",
        items=["📁", "📝", "🌐", "🎵", "⚙"],
    )
    html = _render_ui(obj)
    assert "kf-ui-desktop" in html
    assert "dt-icons" in html
    assert "dt-taskbar" in html
    assert "dt-icon" in html
    assert "📁" in html
    assert "🌐" in html
    assert "Поиск" in html


def test_desktop_screen_defaults():
    obj = ShapeObject(
        object_id="d1", kind="shape", shape_type="ui",
        ui_kind="desktop_screen",
        x=100, y=100, width=1200, height=600,
    )
    html = _render_ui(obj)
    assert "kf-ui-desktop" in html
    assert "📁" in html


def test_new_uikinds_in_schema():
    for kind in ("browser_window", "video_editor", "desktop_screen"):
        obj = ShapeObject(
            object_id="x", kind="shape", shape_type="ui",
            ui_kind=kind, x=0, y=0, width=400, height=300,
        )
        assert obj.ui_kind == kind


def test_unknown_uikind_still_works():
    obj = ShapeObject(
        object_id="c1", kind="shape", shape_type="ui",
        ui_kind="card",
        x=100, y=100, width=400, height=300,
        label="Заголовок",
    )
    html = _render_ui(obj)
    assert "kf-ui-card" in html