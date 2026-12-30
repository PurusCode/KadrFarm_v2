from kadrfarm.llm.schemas import SceneCompositionPlan, StyleBible
from kadrfarm.render.hyperframes import _plan_palette, build_composition_html


def _plan(style):
    return SceneCompositionPlan.model_validate({
        "scene_id": "s_001", "title": "Проверка композиции", "style_bible": style,
        "shots": [{"shot_id": "shot_001", "duration_ms": 6000,
                   "composition": {"objects": [
                       {"kind": "text", "object_id": "headline", "role": "headline",
                        "content": {"text": "Одна визуальная мысль"},
                        "x": 120, "y": 70, "width": 1600, "height": 110,
                        "font_size": 62},
                       {"kind": "shape", "object_id": "hero", "shape_type": "circle",
                        "x": 700, "y": 280, "width": 360, "height": 360,
                        "color": "#3677a8"},
                   ]}}],
    })


def test_sketch_infographic_theme_is_applied_in_html(monkeypatch, tmp_path):
    class Settings:
        root = tmp_path
        kadr_undraw = 0
        kadr_sketch = 0
        kadr_peeps = 0
    monkeypatch.setattr("kadrfarm.config.get_settings", lambda: Settings())
    html = build_composition_html(_plan(StyleBible()))
    assert 'class="sketch-infographic"' in html
    assert "--paper:#f6f2e9" in html
    assert "background:var(--paper)" in html
    assert "#root.sketch-infographic .kf-ui-card" in html
    assert "#root.sketch-infographic .kf-ui-browser .bw-content" in html
    assert "#root.sketch-infographic .kf-ui-calendar .cal-head" in html
    assert "#root.sketch-infographic .kf-ui-desktop .dt-taskbar" in html
    assert "Одна визуальная мысль" in html


def test_palette_rejects_css_injection_values():
    plan = _plan(StyleBible(palette={
        "ink": "#20242a;position:fixed", "paper": "url(javascript:alert(1))",
        "blue": "#123456", "yellow": "#e9b949", "red": "#c6534a",
    }))
    palette = _plan_palette(plan)
    assert palette["ink"] == "#20242a"
    assert palette["paper"] == "#f6f2e9"
    assert palette["blue"] == "#123456"


def test_sketch_theme_remaps_legacy_light_text_to_ink():
    plan = _plan(StyleBible())
    objects = plan.shots[0].composition.objects
    objects[0].color = "#eef4ff"  # legacy dark-theme headline color
    html = build_composition_html(plan)
    assert 'data-obj="headline"' in html
    assert 'color:#20242a;' in html
    assert 'color:#eef4ff;' not in html


def test_sketch_theme_preserves_accent_text_when_contrast_is_sufficient():
    plan = _plan(StyleBible())
    objects = plan.shots[0].composition.objects
    objects[0].color = "#c6534a"
    html = build_composition_html(plan)
    assert 'color:#c6534a;' in html


def test_progress_without_value_is_indeterminate_not_empty():
    from kadrfarm.llm.schemas import ShapeObject
    from kadrfarm.render.hyperframes import _ui_progress

    obj = ShapeObject(
        object_id="install_progress", shape_type="ui", ui_kind="progress",
        x=100, y=100, width=500, height=44, label="Установка", value=None,
    )
    html = _ui_progress(obj)
    assert "progress-indeterminate" in html
    assert "width:28%" not in html  # width belongs to CSS, not a factual percentage
    assert "100%" not in html
