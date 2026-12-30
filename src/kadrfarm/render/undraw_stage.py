"""unDraw -> PNG-фон. Только растровый фон, НЕ для vision-моделей."""
from __future__ import annotations
import urllib.request
from pathlib import Path

UNDRAW_BASE = "https://undraw.co/api/illustrations"

def render_undraw(slug: str, out_png: Path) -> bool:
    url = f"{UNDRAW_BASE}/{slug}.png"  # точный путь сверьте с текущим API undraw.co
    try:
        urllib.request.urlretrieve(url, out_png)
        return out_png.exists()
    except Exception:
        return False