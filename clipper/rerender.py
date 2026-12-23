"""Re-edit an existing clip with the current editor (new layout / new title), from its saved raw cut.

    python -m clipper.rerender 3 [4 5 ...]  [--title "Новый заголовок"]
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db  # noqa: E402
from clipper import editor  # noqa: E402

CFG = json.loads((ROOT / "clipper" / "config.json").read_text(encoding="utf-8"))
NAMES = {c["login"]: c["name"] for c in CFG["channels"]}


def rerender(con, cid, title=None):
    c = dict(con.execute("SELECT * FROM clips WHERE id=?", (cid,)).fetchone())
    d = ROOT / "media" / "clips" / f"{cid:05d}_{c['channel']}"
    src = d / "source.mp4"
    if not src.exists():
        shutil.copy2(d / "raw.mp4", src)
    length = c["clip_end"] - c["clip_start"]
    name = NAMES.get(c["channel"], c["channel"])
    r = editor.make_clip([src], 0, length, d, title or c["title"], f"twitch.tv/{c['channel']}", c["category"] or "",
                         CFG["whisper_model"], burst_off=c["burst_ts"] - c["clip_start"], lang=c["lang"] or "ru",
                         banner=(CFG.get("banner") or {}).get(c["lang"] or "ru"), ads=(CFG.get("ads") or {}).get(c["lang"] or "ru"),
                         title_fn=None if title else (lambda ph: f"{name}: «{ph}»" if ph else None))
    rel = lambda p: str(Path(p).relative_to(ROOT)).replace("\\", "/")
    db.update(con, "clips", cid, file_path=rel(r["file"]), cover_path=rel(r["cover"]), title=r["title"],
              transcript=r["transcript"][:4000], duration=round(length, 1), status="pending", error=None)
    db.log(con, "clip_ready", f"Клип #{cid} перемонтирован ({r['layout']}): {r['title']}", "clip-editor")
    return r


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("ids", type=int, nargs="+")
    ap.add_argument("--title")
    a = ap.parse_args()
    con = db.connect()
    for i in a.ids:
        r = rerender(con, i, a.title)
        print(i, r["layout"], r["cam"], r["title"])
