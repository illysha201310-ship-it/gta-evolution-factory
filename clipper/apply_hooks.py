"""Burn the copywriter's on-screen hooks (copy_manual.json `hook`) into the videos.  python -m clipper.apply_hooks"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
d = json.loads((ROOT / "clipper" / "copy_manual.json").read_text(encoding="utf-8"))
args = [f"{k}={v['hook']}" for k, v in d.items() if k.isdigit() and v.get("hook")]
done = json.loads((ROOT / "data" / "hooks_done.json").read_text(encoding="utf-8")) if (ROOT / "data" / "hooks_done.json").exists() else []
sys.path.insert(0, str(ROOT))
from company import db  # noqa: E402
con = db.init()
db.set_setting(con, "tg_hold", "on")          # don't send old versions to Telegram while re-rendering
for a in args:
    if a in done:
        continue
    r = subprocess.run([sys.executable, "-m", "clipper.retitle", a], cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    print(r.stdout.strip().splitlines()[-1:] or r.stderr[-200:], flush=True)
    done.append(a)
    (ROOT / "data" / "hooks_done.json").write_text(json.dumps(done, ensure_ascii=False), encoding="utf-8")
db.set_setting(con, "tg_hold", "off")
print("all hooks applied")
