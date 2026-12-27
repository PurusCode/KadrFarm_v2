import json, sys
from pathlib import Path

sb_path = Path(sys.argv[1])
n = int(sys.argv[2]) if len(sys.argv) > 2 else 2
d = json.loads(sb_path.read_text(encoding="utf-8"))
d["scenes"] = d["scenes"][:n]
out = sb_path.with_name(f"storyboard_{n}scenes.json")
out.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"Saved {out} ({len(d['scenes'])} scenes)")

# summary
for s in d["scenes"]:
    print(f"  {s['scene_id']} {s.get('archetype','?'):12s} | {s['title']}")