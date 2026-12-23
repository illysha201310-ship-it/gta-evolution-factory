"""Re-edit every RU clip that has no sponsor ads yet, keeping its status (approved ones are re-exported).

    python -m clipper.rebanner
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db  # noqa: E402
from clipper import publish  # noqa: E402
from clipper.rerender import rerender  # noqa: E402

con = db.connect()
todo = [dict(r) for r in con.execute("SELECT * FROM clips WHERE COALESCE(lang,'ru')='ru' AND file_path IS NOT NULL "
                                     "AND status IN ('approved','published','pending') ORDER BY id")]
done = 0
for c in todo:
    d = ROOT / "media" / "clips" / f"{c['id']:05d}_{c['channel']}"
    if (d / "adlabel.png").exists() or not (d / "raw.mp4").exists():
        continue
    try:
        rerender(con, c["id"], c["title"])
        db.update(con, "clips", c["id"], status=c["status"])
        if c["status"] == "approved":
            publish.export(con, c["id"], actor="clip-editor")
        done += 1
        print("ok", c["id"], flush=True)
    except Exception as e:
        print("fail", c["id"], e, flush=True)
db.log(con, "clip_ready", f"Баннеры Playerok добавлены в {done} старых RU-клипов", "clip-editor")
print("done", done)
