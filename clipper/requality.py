"""Re-edit the clips currently picked for posting with the current (better) editor: sharper scaling, higher bitrate,
complete-sentence titles (or a hook title), campaign clips without banners/ads. Keeps them approved and exported.
    python -m clipper.requality            (everything in ВЫЛОЖИТЬ)
"""
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db  # noqa: E402
from clipper import editor, publish  # noqa: E402
from clipper.run import auto_title  # noqa: E402


def main():
    con = db.init()
    conf = publish.cfg()
    names = {c["login"]: c["name"] for c in conf["channels"]}
    ids = sorted({int(m.group(1)) for f in (ROOT / "ВЫЛОЖИТЬ").glob("*/*.mp4") if not f.parent.name.startswith("✅")
                  for m in [re.search(r"#(\d+)", f.stem)] if m})
    done = 0
    for cid in ids:
        c = dict(con.execute("SELECT * FROM clips WHERE id=?", (cid,)).fetchone())
        if (c.get("source_id") or "").startswith("tw:"):
            continue                                          # community clips: source is already the original
        d = ROOT / "media" / "clips" / f"{cid:05d}_{c['channel']}"
        if not (d / "raw.mp4").exists():
            continue
        src = d / "source.mp4"
        shutil.copy2(d / "raw.mp4", src)
        lang = c["lang"] or "ru"
        name = names.get(c["channel"], c["streamer"])
        camp = publish.campaign_for(conf, c["channel"], c.get("source_id"))
        top = json.loads(c["top_msgs"] or "[]")
        hook = auto_title(name, top, lang)[0]
        qfmt = (lambda ph: f"{name}: «{ph}»" if ph else None) if lang == "ru" else (lambda ph: f"{name}: “{ph}”" if ph else None)
        try:
            r = editor.make_clip([src], 0, c["clip_end"] - c["clip_start"], d, hook, f"twitch.tv/{c['channel']}",
                                 c["category"] or "", conf.get("whisper_model", "small"),
                                 burst_off=c["burst_ts"] - c["clip_start"], lang=lang, title_fn=qfmt,
                                 banner=None if camp else (conf.get("banner") or {}).get(lang),
                                 ads=None if camp else (conf.get("ads") or {}).get(lang))
        finally:
            src.unlink(missing_ok=True)
        rel = lambda p: str(Path(p).relative_to(ROOT)).replace("\\", "/")
        db.update(con, "clips", cid, file_path=rel(r["file"]), cover_path=rel(r["cover"]), title=r["title"],
                  transcript=r["transcript"][:4000], emotion=(r.get("emotion") or {}).get("score"))
        publish.export(con, cid, actor="clip-qa")
        # drop old copies in ВЫЛОЖИТЬ so the curator relinks the new file and the bot re-sends it
        for f in (ROOT / "ВЫЛОЖИТЬ").glob(f"*/*#{cid}.*"):
            if not f.parent.name.startswith("✅"):
                f.unlink(missing_ok=True)
        done += 1
        print(cid, r["title"], flush=True)
    db.log(con, "clip_ready", f"Режиссёр перемонтировал {done} клипов из «ВЫЛОЖИТЬ» в новом качестве", "montage-director")
    print("done", done)


if __name__ == "__main__":
    main()
