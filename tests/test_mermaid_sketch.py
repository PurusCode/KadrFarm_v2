from pathlib import Path
import pytest
from kadrfarm.render.mermaid_sketch import _mermaid_code, _safe_label


def test_safe_label_removes_mermaid_delimiters_and_line_breaks():
    label = _safe_label('A "node" | B {init}\n%% comment')
    assert '"' not in label
    assert "|" not in label
    assert "{" not in label and "}" not in label
    assert "\n" not in label


def test_mermaid_rejects_invalid_node_ids():
    with pytest.raises(ValueError, match="Invalid Mermaid node id"):
        _mermaid_code({"layout": "flow", "nodes": [{"id": "a]; click", "label": "x"}], "edges": []})


def test_mermaid_rejects_unknown_edge_endpoint():
    with pytest.raises(ValueError, match="unknown node"):
        _mermaid_code({"layout": "flow", "nodes": [{"id": "a", "label": "A"}],
                       "edges": [{"from": "a", "to": "missing"}]})


def test_mermaid_accepts_simple_valid_flow():
    code = _mermaid_code({"layout": "flow", "nodes": [
        {"id": "a", "label": "Запрос"}, {"id": "b", "label": "Ответ"}],
        "edges": [{"from": "a", "to": "b", "label": "данные"}]})
    assert "flowchart LR" in code
    assert "Запрос" in code and "Ответ" in code


def test_mermaid_wraps_long_node_and_edge_labels_for_video_readability():
    code = _mermaid_code({"layout": "flow", "nodes": [
        {"id": "a", "label": "История фотографий пользователя"},
        {"id": "b", "label": "Сохранение в заметки"},
    ], "edges": [{"from": "a", "to": "b", "label": "создать и переместить"}]})
    assert "<br/>" in code
    assert "История фотографий" in code
    assert "создать и<br/>переместить" in code


def test_mermaid_render_html_uses_larger_type_and_compact_flow_spacing(monkeypatch, tmp_path):
    from kadrfarm.render import mermaid_sketch

    captured = {}
    class Locator:
        def __init__(self): self.first = self
        def screenshot(self, path, omit_background=True):
            Path(path).write_bytes(b"test-png")
    class Page:
        def __init__(self): self.loc = Locator()
        def goto(self, *args, **kwargs): pass
        def wait_for_selector(self, *args, **kwargs): pass
        def wait_for_timeout(self, *args, **kwargs): pass
        def locator(self, selector): return self.loc
    class Browser:
        def new_page(self, **kwargs): return Page()
        def close(self): pass
    class Chromium:
        def launch(self, **kwargs): return Browser()
    class Playwright:
        chromium = Chromium()
    class Manager:
        def __enter__(self): return self
        def __exit__(self, *args): pass
    class PlaywrightAPI:
        def __enter__(self): return Playwright()
        def __exit__(self, *args): pass
    import sys, types
    fake = types.SimpleNamespace(sync_playwright=lambda: PlaywrightAPI())
    monkeypatch.setitem(sys.modules, "playwright", types.SimpleNamespace(sync_api=fake))
    monkeypatch.setitem(sys.modules, "playwright.sync_api", fake)
    output = tmp_path / "flow.png"
    ok = mermaid_sketch.render_sketch({"layout": "flow", "nodes": [
        {"id": "a", "label": "Photos"}, {"id": "b", "label": "Notes"},
    ], "edges": [{"from": "a", "to": "b", "label": "save"}]}, output)
    assert ok and output.read_bytes() == b"test-png"
    html = output.with_suffix(".html").read_text(encoding="utf-8")
    assert "fontSize:'30px'" in html
    assert "nodeSpacing:34" in html and "rankSpacing:52" in html
