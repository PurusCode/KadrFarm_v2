"""Mermaid handDrawn -> PNG. 0 ₽, без генерации изображений."""
from __future__ import annotations
import json
import re
from pathlib import Path

def _safe_node_id(value: object) -> str:
    text = str(value or "")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,31}", text):
        raise ValueError(f"Invalid Mermaid node id: {text!r}")
    return text


def _safe_label(value: object) -> str:
    # Mermaid labels are model-provided. Remove delimiters/directive characters
    # rather than trusting quoted labels to protect the diagram grammar.
    text = " ".join(str(value or "").split())
    text = text.replace('"', "'").replace("<", "‹").replace(">", "›")
    text = re.sub(r"[\[\]{}|;=]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:120]


def _wrap_mermaid_label(value: object, max_chars: int) -> str:
    """Wrap sanitized model text into short visual lines without changing words."""
    text = _safe_label(value)
    words = text.split()
    if not words:
        return ""
    lines: list[str] = []
    current = ""
    for word in words:
        if current and len(current) + 1 + len(word) > max_chars:
            lines.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    if current:
        lines.append(current)
    # Mermaid supports HTML line breaks in quoted flowchart labels.
    return "<br/>".join(lines)


def _mermaid_code(spec: dict) -> str:
    layout = str(spec.get("layout", "flow")).casefold()
    if layout not in {"flow", "compare", "stat"}:
        raise ValueError(f"Unsupported Mermaid layout: {layout!r}")
    nodes = spec.get("nodes", [])
    edges = spec.get("edges", [])
    if not isinstance(nodes, list) or not 1 <= len(nodes) <= 6:
        raise ValueError("Mermaid sketch needs 1..6 nodes")
    if not isinstance(edges, list) or len(edges) > 8:
        raise ValueError("Mermaid sketch supports at most 8 edges")
    lines = ["flowchart " + ("LR" if layout != "compare" else "TB")]
    known = set()
    for node in nodes:
        node_id = _safe_node_id(node.get("id"))
        if node_id in known:
            raise ValueError(f"Duplicate Mermaid node id: {node_id}")
        known.add(node_id)
        label = _wrap_mermaid_label(node.get("label"), max_chars=18)
        color = str(node.get("color") or "#3677a8")
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
            color = "#3677a8"
        lines.append(f'  {node_id}["{label}"]')
        lines.append(
            f'  style {node_id} fill:#fffdf8,stroke:{color},'
            'stroke-width:2px,color:#20242a'
        )
    for edge in edges:
        source = _safe_node_id(edge.get("from"))
        target = _safe_node_id(edge.get("to"))
        if source not in known or target not in known:
            raise ValueError(f"Mermaid edge references an unknown node: {source}->{target}")
        label = _wrap_mermaid_label(edge.get("label"), max_chars=15)
        edge_text = f'|{label}|' if label else ""
        lines.append(f'  {source} -->{edge_text} {target}')
    return "\n".join(lines)


def render_sketch(spec: dict, out_png: Path, w: int = 1920, h: int = 1080) -> bool:
    import traceback, logging
    _log = logging.getLogger(__name__)

    code = _mermaid_code(spec)
    out_png = Path(out_png).resolve()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_png.with_suffix(".html")

    lib = Path(__file__).resolve().parents[3] / "assets" / "lib" / "mermaid.min.js"
    src = lib.resolve().as_uri() if lib.exists() else \
          "https://cdn.jsdelivr.net/npm/mermaid@12.4.1/dist/mermaid.min.js"

    html = f"""<!doctype html><html><head><meta charset="utf-8">
<script src="{src}"></script>
<style>html,body{{margin:0;background:transparent}}</style>
</head><body>
<pre class="mermaid">%%{{init:{{'look':'handDrawn','handDrawnSeed':42,'theme':'base'}}}}%%
{code}</pre>
<script>mermaid.initialize({{startOnLoad:true,theme:'base',
  flowchart:{{htmlLabels:true,nodeSpacing:34,rankSpacing:52,padding:18,curve:'linear'}},
  themeVariables:{{background:'transparent',primaryColor:'#fffdf8',
  primaryTextColor:'#20242a',primaryBorderColor:'#3677a8',lineColor:'#3677a8',
  secondaryColor:'#f6f2e9',tertiaryColor:'#fffdf8',fontFamily:'Segoe UI',
  fontSize:'30px'}}}});</script></body></html>"""
    tmp.write_text(html, encoding="utf-8")

    browser = None
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            pg = browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=2)
            pg.goto(tmp.as_uri(), wait_until="networkidle")
            pg.wait_for_selector("svg", timeout=30000)
            pg.wait_for_timeout(400)
            pg.locator("svg").first.screenshot(path=str(out_png), omit_background=True)
        if not (out_png.exists() and out_png.stat().st_size > 0):
            _log.warning("P0.3 sketch render produced empty PNG: %s", out_png)
            return False
        return True
    except Exception as e:
        _log.error("P0.3 sketch render failed: %s: %s", type(e).__name__, e)
        _log.debug("traceback:\n%s", traceback.format_exc())
        return False
    finally:
        if browser is not None:
            try:
                browser.close()
            except Exception:
                pass

