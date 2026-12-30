"""Open Peeps (DiceBear) -> PNG. A seed keeps the character stable."""
from __future__ import annotations

import urllib.request
from pathlib import Path
from urllib.parse import quote

DICEBEAR = "https://api.dicebear.com/11.x/open-peeps/png"


def render_peeps(seed: str, out_png: Path, size: int = 512) -> bool:
    url = f"{DICEBEAR}?seed={quote(seed)}&size={size}&backgroundType=transparent"
    target = Path(out_png)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        request = urllib.request.Request(
            url, headers={"User-Agent": "KadrFarm/2.0 hybrid-assets"}
        )
        with urllib.request.urlopen(request, timeout=25) as response:
            data = response.read()
        if not data:
            return False
        target.write_bytes(data)
        return target.is_file() and target.stat().st_size > 0
    except Exception:
        return False
