"""Re-check already approved clips with the Emotions agent; clips where the streamer did not react are pulled
(the curator then replaces them in the ВЫЛОЖИТЬ folders).   python -m clipper.regrade"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db  # noqa: E402
from clipper import editor, emotion, publish  # noqa: E402

con = db.init()
conf = publish.cfg()
need = conf.get("qc", {}).get("min_emotion", 3.0)
rows = [dict(r) for r in con.execute("SELECT * FROM clips WHERE status='approved' AND emotion IS NULL "
                                     "AND (source_id IS NULL OR source_id NOT LIKE 'tw:%') ORDER BY id DESC")]
kept = pulled = 0
for c in rows:
    raw = ROOT / "media" / "clips" / f"{c['id']:05d}_{c['channel']}" / "raw.mp4"
    if not raw.exists():
        continue
    L = c["clip_end"] - c["clip_start"]
    e = emotion.analyze(raw, editor.detect_facecam(raw, L), L, c["burst_ts"] - c["clip_start"], c["transcript"] or "")
    db.update(con, "clips", c["id"], emotion=e["score"])
    if e["score"] < need:
        db.update(con, "clips", c["id"], status="rejected", decided_at=db.now(),
                  error=f"QC (Эмоции): стример почти не реагирует ({e['score']}/10)")
        pulled += 1
    else:
        kept += 1
    print(c["id"], c["streamer"], e["score"], flush=True)
db.log(con, "qc_regrade", f"Эмоции: перепроверено {kept + pulled} клипов — оставлено {kept}, убрано {pulled} "
                          f"(стример не угарал)", "emotion-analyst")
print("kept", kept, "pulled", pulled)
