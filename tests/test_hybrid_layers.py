from pathlib import Path

from kadrfarm.llm.schemas import SceneCompositionPlan, Storyboard, StoryboardScene
from kadrfarm.render.hybrid_layers import (
    dedupe_sketch_flow_objects,
    prepare_hybrid_storyboard,
    empty_panel_frame_ids,
    enforce_sketch_composition_budget,
)


class Settings:
    def __init__(self, root, sketch=0, peeps=0, undraw=0):
        self.root = Path(root)
        self.kadr_sketch = sketch
        self.kadr_peeps = peeps
        self.kadr_undraw = undraw


def _flow_plan():
    return SceneCompositionPlan.model_validate({
        "scene_id": "s_009",
        "title": "Siri flow",
        "shots": [{
            "shot_id": "shot_001",
            "duration_ms": 6000,
            "composition": {"objects": [
                {"kind": "text", "object_id": "headline", "role": "headline",
                 "content": {"text": "Сири ведёт цепочку команд"},
                 "x": 100, "y": 80, "width": 1700, "font_size": 60},
                {"kind": "shape", "object_id": "card_photos", "shape_type": "ui",
                 "ui_kind": "card", "label": "Фото", "x": 100, "y": 300,
                 "width": 300, "height": 240},
                {"kind": "shape", "object_id": "card_notes", "shape_type": "ui",
                 "ui_kind": "card", "label": "Заметки", "x": 500, "y": 300,
                 "width": 300, "height": 240},
                {"kind": "shape", "object_id": "notes_row", "shape_type": "ui",
                 "ui_kind": "list_row", "label": "Кафе", "x": 520, "y": 380,
                 "width": 260, "height": 50},
                {"kind": "shape", "object_id": "notes_row_2", "shape_type": "ui",
                 "ui_kind": "list_row", "label": "Парк", "x": 520, "y": 440,
                 "width": 260, "height": 50},
                {"kind": "shape", "object_id": "card_files", "shape_type": "ui",
                 "ui_kind": "card", "label": "Файлы", "x": 900, "y": 300,
                 "width": 300, "height": 240},
                {"kind": "shape", "object_id": "file_thumb", "shape_type": "ui",
                 "ui_kind": "icon", "label": "Снимок", "x": 920, "y": 380,
                 "width": 60, "height": 60},
                {"kind": "shape", "object_id": "card_folder", "shape_type": "ui",
                 "ui_kind": "card", "label": "Новая папка", "x": 1300, "y": 300,
                 "width": 300, "height": 240},
                {"kind": "shape", "object_id": "arrow_1", "shape_type": "arrow",
                 "start_object_id": "card_photos", "end_object_id": "card_notes"},
                {"kind": "shape", "object_id": "arrow_2", "shape_type": "arrow",
                 "start_object_id": "card_notes", "end_object_id": "card_files"},
                {"kind": "shape", "object_id": "arrow_3", "shape_type": "arrow",
                 "start_object_id": "card_files", "end_object_id": "card_folder"},
                {"kind": "text", "object_id": "caption", "role": "caption",
                 "content": {"text": "Это одна цепочка действий."},
                 "x": 100, "y": 850, "width": 1700, "font_size": 40},
            ]},
            "events": [
                {"event_id": f"ev_{name}", "action": "show",
                 "target_object_id": name, "start_ms": 100, "duration_ms": 250}
                for name in ["headline", "card_photos", "card_notes", "notes_row",
                             "notes_row_2", "card_files", "file_thumb", "card_folder",
                             "arrow_1", "arrow_2", "arrow_3", "caption"]
            ],
        }],
    })


def test_rich_native_flow_suppresses_duplicate_sketch_and_keeps_details():
    scene = StoryboardScene(
        scene_id="s_009", title="Siri", goal="flow",
        narration="Photos to Notes to Files to Folder",
        sketch={"layout": "flow", "nodes": [
            {"id": "p", "label": "Photos"},
            {"id": "n", "label": "Notes"},
            {"id": "f", "label": "Files"},
            {"id": "d", "label": "Папка"},
        ], "edges": [
            {"from": "p", "to": "n"}, {"from": "n", "to": "f"},
            {"from": "f", "to": "d"},
        ]},
    )
    plan = _flow_plan()
    before = len(plan.shots[0].composition.objects)
    removed = dedupe_sketch_flow_objects(plan, scene)
    assert removed == 0
    assert plan.render_sketch is False
    assert len(plan.shots[0].composition.objects) == before
    object_ids = {obj.object_id for obj in plan.shots[0].composition.objects}
    assert {"card_photos", "card_notes", "notes_row", "notes_row_2",
            "card_files", "file_thumb", "card_folder"} <= object_ids
    assert "native UI cards contain additional scene details" in (plan.notes or "")


def test_simple_flow_removes_native_duplicates_and_keeps_sketch():
    scene = StoryboardScene(
        scene_id="s_002", title="Install", goal="flow",
        sketch={"layout": "flow", "nodes": [
            {"id": "a", "label": "Запуск"},
            {"id": "b", "label": "Загрузка"},
            {"id": "c", "label": "Подготовка"},
            {"id": "d", "label": "Перезагрузки"},
            {"id": "e", "label": "Готово"},
        ], "edges": [
            {"from": "a", "to": "b"}, {"from": "b", "to": "c"},
            {"from": "c", "to": "d"}, {"from": "d", "to": "e"},
        ]},
    )
    plan = _flow_plan()
    # Replace the rich cards with a plain row of flow nodes, like the observed s_002 plan.
    objects = plan.shots[0].composition.objects
    headline = next(o for o in objects if o.object_id == "headline")
    caption = next(o for o in objects if o.object_id == "caption")
    from kadrfarm.llm.schemas import ShapeObject
    nodes = [
        ShapeObject(object_id=f"node_{i}", shape_type="ui", ui_kind="flow_node",
                    label=label, x=200 + i * 350, y=300, width=260, height=80)
        for i, label in enumerate(["Загрузка", "Подготовка", "Перезагрузки", "Готово"])
    ]
    connectors = [
        ShapeObject(object_id=f"edge_{i}", shape_type="arrow",
                    start_object_id=f"node_{i}", end_object_id=f"node_{i+1}")
        for i in range(3)
    ]
    plan.shots[0].composition.objects = [headline, caption, *nodes, *connectors]
    from kadrfarm.llm.schemas import Event
    plan.shots[0].events = [
        Event(event_id=f"show_{i}", action="show", target_object_id=o.object_id,
              start_ms=i * 100, duration_ms=250)
        for i, o in enumerate([headline, *nodes, caption, *connectors])
    ]
    removed = dedupe_sketch_flow_objects(plan, scene)
    assert removed == 7
    assert plan.render_sketch is True
    assert {o.object_id for o in plan.shots[0].composition.objects} == {"headline", "caption"}
    assert all(ev.target_object_id in {"headline", "caption"} for ev in plan.shots[0].events)


def test_dedupe_is_conservative_for_non_flow_sketch():
    scene = StoryboardScene(
        scene_id="s_001", title="Not a flow", goal="compare",
        sketch={"layout": "compare", "nodes": [
            {"id": "a", "label": "A"}, {"id": "b", "label": "B"},
            {"id": "c", "label": "C"},
        ], "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "c"}]},
    )
    plan = _flow_plan()
    before = len(plan.shots[0].composition.objects)
    assert dedupe_sketch_flow_objects(plan, scene) == 0
    assert len(plan.shots[0].composition.objects) == before


def test_disabled_layers_are_not_claimed_in_director_copy(tmp_path):
    storyboard = Storyboard(
        title="Test",
        scenes=[StoryboardScene(
            scene_id="s_001", title="Scene", goal="Goal",
            sketch={"layout": "flow", "nodes": [], "edges": []},
            peeps=[{"id": "hero", "seed": "Felix", "x": 0.5, "y": 0.5}],
            undraw="unused-slug",
        )],
    )
    active = prepare_hybrid_storyboard(storyboard, Settings(tmp_path))
    assert active.scenes[0].sketch is None
    assert active.scenes[0].peeps is None
    assert active.scenes[0].undraw is None
    # The persisted/original storyboard is deliberately unchanged.
    assert storyboard.scenes[0].sketch is not None
    assert storyboard.scenes[0].peeps is not None


def test_enabled_sketch_reuses_existing_asset_without_playwright(tmp_path):
    from kadrfarm.render import hybrid_layers

    target = tmp_path / "assets" / "sketch" / "s_001.png"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"existing-png-test-stub")
    from kadrfarm.render.hybrid_layers import _spec_hash
    spec = {"layout": "flow", "nodes": [], "edges": []}
    target.with_suffix(".png.sha256").write_text(
        _spec_hash({"renderer": "mermaid-handdrawn-12.4.1-v2", "spec": spec}),
        encoding="ascii",
    )
    storyboard = Storyboard(
        title="Test",
        scenes=[StoryboardScene(
            scene_id="s_001", title="Scene", goal="Goal",
            sketch=spec,
        )],
    )
    active = prepare_hybrid_storyboard(storyboard, Settings(tmp_path, sketch=1))
    assert active.scenes[0].sketch is not None


def test_undraw_legacy_flag_is_ignored_without_blocking_storyboard(tmp_path, caplog):
    storyboard = Storyboard(
        title="Test",
        scenes=[StoryboardScene(
            scene_id="s_001", title="Scene", goal="Goal", undraw="office-work",
        )],
    )
    settings = Settings(tmp_path, undraw=1)
    active = prepare_hybrid_storyboard(storyboard, settings)
    assert active.scenes[0].undraw is None
    assert storyboard.scenes[0].undraw == "office-work"
    assert "KADR_UNDRAW=1 is ignored" in caplog.text


def test_undraw_legacy_flag_does_not_block_native_html_render(monkeypatch, tmp_path):
    from kadrfarm.render.hyperframes import _inject_layers

    class RenderSettings:
        root = tmp_path
        kadr_undraw = 1
        kadr_sketch = 0
        kadr_peeps = 0

    monkeypatch.setattr("kadrfarm.config.get_settings", lambda: RenderSettings())
    plan = _flow_plan()
    html = '<div id="root"><div class="grid-bg"></div><div class="shot"></div></div></body>'
    assert _inject_layers(html, plan) == html


def test_sketch_image_is_inserted_inside_root(monkeypatch, tmp_path):
    from kadrfarm.config import get_settings
    from kadrfarm.render.hyperframes import _inject_layers

    class RenderSettings:
        root = tmp_path
        kadr_undraw = 0
        kadr_sketch = 1
        kadr_peeps = 0

    asset = tmp_path / "assets" / "sketch" / "s_009.png"
    asset.parent.mkdir(parents=True)
    asset.write_bytes(b"test-png")
    monkeypatch.setattr("kadrfarm.config.get_settings", lambda: RenderSettings())
    plan = _flow_plan()
    plan.render_sketch = True
    html = '<div id="root"><div class="grid-bg"></div><div class="shot"></div></div></body>'
    result = _inject_layers(html, plan)
    assert result.index("data:image/png;base64,") < result.index('<div class="shot">')
    assert result.index("data:image/png;base64,") < result.index("</div></body>")


def test_sketch_image_can_be_suppressed_for_rich_native_flow(monkeypatch, tmp_path):
    from kadrfarm.render.hyperframes import _inject_layers
    from kadrfarm.config import get_settings

    class RenderSettings:
        root = tmp_path
        kadr_undraw = 0
        kadr_sketch = 1
        kadr_peeps = 0

    asset = tmp_path / "assets" / "sketch" / "s_009.png"
    asset.parent.mkdir(parents=True)
    asset.write_bytes(b"test-png")
    monkeypatch.setattr("kadrfarm.config.get_settings", lambda: RenderSettings())
    plan = _flow_plan()
    plan.render_sketch = False
    html = '<div id="root"><div class="grid-bg"></div><div class="shot"></div></div></body>'
    result = _inject_layers(html, plan)
    assert "data:image/png;base64," not in result


def test_empty_panel_frame_detector_ignores_frame_header_and_finds_real_child():
    from kadrfarm.llm.schemas import ShapeObject

    plan = _flow_plan()
    shot = plan.shots[0]
    frame = ShapeObject(object_id="empty_panel", shape_type="ui", ui_kind="panel_frame",
                        label="Пустая область", x=1600, y=600, width=250, height=200)
    shot.composition.objects.append(frame)
    assert empty_panel_frame_ids(plan) == ["empty_panel"]

    child = ShapeObject(object_id="panel_icon", shape_type="circle",
                        x=1650, y=650, width=80, height=80)
    shot.composition.objects.append(child)
    assert empty_panel_frame_ids(plan) == []


def test_stale_sketch_cache_is_regenerated(tmp_path, monkeypatch):
    from kadrfarm.render import mermaid_sketch

    target = tmp_path / "assets" / "sketch" / "s_003.png"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"old-stale-png")
    target.with_suffix(".png.sha256").write_text("old-hash\n", encoding="ascii")
    calls = []

    def fake_render(spec, out_path):
        calls.append(spec)
        Path(out_path).write_bytes(b"new-rendered-png")
        return True

    monkeypatch.setattr(mermaid_sketch, "render_sketch", fake_render)
    spec = {"layout": "flow", "nodes": [{"id": "a", "label": "Start"}], "edges": []}
    storyboard = Storyboard(
        title="Test",
        scenes=[StoryboardScene(
            scene_id="s_003", title="Scene", goal="Goal", sketch=spec,
        )],
    )
    active = prepare_hybrid_storyboard(storyboard, Settings(tmp_path, sketch=1))

    assert active.scenes[0].sketch is not None
    assert calls == [spec]
    assert target.read_bytes() == b"new-rendered-png"
    assert target.with_suffix(".png.sha256").read_text(encoding="ascii").strip()


def test_flow_sketch_guard_removes_foreground_intruders_but_keeps_query_bar():
    from kadrfarm.render.visual_layout import build_layout_contract
    scene = StoryboardScene(
        scene_id="s_009", title="Siri chain", goal="Explain a flow", visual_mode="flow",
        sketch={"layout": "flow", "nodes": [
            {"id": "p", "label": "Photos"}, {"id": "n", "label": "Notes"},
            {"id": "f", "label": "Files"}, {"id": "d", "label": "Folder"},
        ], "edges": [
            {"from": "p", "to": "n"}, {"from": "n", "to": "f"}, {"from": "f", "to": "d"},
        ]},
    )
    plan = SceneCompositionPlan.model_validate({
        "scene_id": "s_009", "title": "Siri chain", "visual_mode": "flow",
        "render_sketch": True,
        "layout_contract": build_layout_contract(scene, sketch_active=True),
        "shots": [{"shot_id": "shot_001", "duration_ms": 6000,
            "composition": {"objects": [
                {"kind": "text", "object_id": "headline", "role": "headline",
                 "content": {"text": "Одна цепочка"}, "x": 100, "y": 80,
                 "width": 1700, "height": 90, "font_size": 60},
                {"kind": "shape", "object_id": "search_bar", "shape_type": "ui",
                 "ui_kind": "search_bar", "label": "Найди места", "x": 400, "y": 190,
                 "width": 1000, "height": 95},
                {"kind": "shape", "object_id": "mic", "shape_type": "ui",
                 "ui_kind": "icon", "label": "Голос", "x": 1280, "y": 194,
                 "width": 90, "height": 90},
                {"kind": "shape", "object_id": "check_1", "shape_type": "ui",
                 "ui_kind": "icon", "label": "Готово", "x": 500, "y": 330,
                 "width": 100, "height": 100},
                {"kind": "shape", "object_id": "photo_card", "shape_type": "ui",
                 "ui_kind": "card", "label": "Фото", "x": 110, "y": 640,
                 "width": 340, "height": 150},
                {"kind": "shape", "object_id": "edge_1", "shape_type": "arrow",
                 "start_object_id": "search_bar", "end_object_id": "mic"},
                {"kind": "text", "object_id": "extra_label", "role": "label",
                 "content": {"text": "Повтор узла"}, "x": 760, "y": 500,
                 "width": 300, "height": 50, "font_size": 28},
                {"kind": "text", "object_id": "caption", "role": "caption",
                 "content": {"text": "Основной текст"}, "x": 120, "y": 850,
                 "width": 1680, "height": 100, "font_size": 42},
            ]}, "events": [
                {"event_id": f"show_{oid}", "action": "show", "target_object_id": oid,
                 "start_ms": 100, "duration_ms": 250}
                for oid in ["headline", "search_bar", "mic", "check_1", "photo_card",
                            "edge_1", "extra_label", "caption"]
            ]}],
    })
    removed = enforce_sketch_composition_budget(plan, scene)
    assert removed == 4
    remaining = {obj.object_id for obj in plan.shots[0].composition.objects}
    assert remaining == {"headline", "search_bar", "mic", "caption"}
    assert all(ev.target_object_id in remaining for ev in plan.shots[0].events)
    assert "FLOW guard" in (plan.notes or "")
    assert enforce_sketch_composition_budget(plan, scene) == 0  # idempotent


def test_flow_sketch_guard_removes_small_edge_intrusion_from_diagram_zone():
    from kadrfarm.render.visual_layout import build_layout_contract
    scene = StoryboardScene(
        scene_id="s_009", title="Native", goal="Native", visual_mode="flow",
        sketch={"layout": "flow", "nodes": [
            {"id": "a", "label": "A"}, {"id": "b", "label": "B"},
        ], "edges": [{"from": "a", "to": "b"}]},
    )
    plan = SceneCompositionPlan.model_validate({
        "scene_id": "s_009", "title": "Native", "visual_mode": "flow",
        "render_sketch": True,
        "layout_contract": build_layout_contract(scene, sketch_active=True),
        "shots": [{"shot_id": "shot_001", "duration_ms": 6000,
            "composition": {"objects": [
                {"kind": "text", "object_id": "headline", "role": "headline",
                 "content": {"text": "Цепочка"}, "x": 100, "y": 80,
                 "width": 1700, "height": 90, "font_size": 60},
                {"kind": "shape", "object_id": "badge_folder", "shape_type": "ui",
                 "ui_kind": "badge", "label": "Папка создана", "x": 1180,
                 "y": 748, "width": 560, "height": 60},
                {"kind": "text", "object_id": "caption", "role": "caption",
                 "content": {"text": "Пояснение"}, "x": 120, "y": 850,
                 "width": 1680, "height": 100, "font_size": 42},
            ]}, "events": [
                {"event_id": "show_badge", "action": "show",
                 "target_object_id": "badge_folder", "start_ms": 100,
                 "duration_ms": 200},
            ]}],
    })
    # Only 7 px of this 60 px badge overlaps the Mermaid zone. It still
    # visually nicks the diagram and must be removed by the 8% guard.
    removed = enforce_sketch_composition_budget(plan, scene)
    remaining = {obj.object_id for obj in plan.shots[0].composition.objects}
    assert removed == 1
    assert remaining == {"headline", "caption"}
    assert plan.shots[0].events == []


def test_flow_sketch_guard_is_disabled_for_native_flow_plan():
    scene = StoryboardScene(
        scene_id="s_009", title="Native", goal="Native", visual_mode="flow",
        sketch={"layout": "flow", "nodes": [
            {"id": "a", "label": "A"}, {"id": "b", "label": "B"},
        ], "edges": [{"from": "a", "to": "b"}]},
    )
    plan = _flow_plan()
    plan.render_sketch = False
    before = len(plan.shots[0].composition.objects)
    assert enforce_sketch_composition_budget(plan, scene) == 0
    assert len(plan.shots[0].composition.objects) == before
