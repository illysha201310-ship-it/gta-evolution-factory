"""Replace weak / fragment titles ("and I go to my", "222222") with a hook title and re-burn the video.
    python -m clipper.retitle            (auto-detect weak titles among approved clips)
    python -m clipper.retitle 21 268     (only these)
    python -m clipper.retitle "235=Kai Cenat was NOT ready 😳"   (own title)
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


def weak(title):
    m = re.search(r"[«“](.*)[»”]", title or "")
    if not m:
        return False
    q = m.group(1)
    w = [x.strip(".,!?…\"'").lower() for x in q.split()]
    letters = re.sub(r"[^a-zа-яё]", "", q.lower())
    dangling = {"to", "the", "a", "an", "and", "of", "for", "in", "on", "with", "but", "so", "or", "my", "your", "at",
                "as", "is", "и", "в", "с", "а", "но", "на", "к", "у", "что", "я", "по", "же"}
    return (not w or (w[-1] in dangling and not q.rstrip().endswith(("?", "!"))) or len(set(letters)) <= 3 or len(letters) < 4
            or re.search(r"(.)\1\1", letters) is not None)


def main():
    con = db.init()
    conf = publish.cfg()
    names = {c["login"]: c["name"] for c in conf["channels"]}
    custom = {int(a.split("=", 1)[0]): a.split("=", 1)[1] for a in sys.argv[1:] if "=" in a}
    ids = [int(a.split("=", 1)[0]) for a in sys.argv[1:]] or [r[0] for r in con.execute(
        "SELECT id, title FROM clips WHERE status='approved'") if weak(r[1])]
    done = 0
    for cid in ids:
        c = dict(con.execute("SELECT * FROM clips WHERE id=?", (cid,)).fetchone())
        d = ROOT / "media" / "clips" / f"{cid:05d}_{c['channel']}"
        if not (d / "raw.mp4").exists():
            print(cid, "no raw.mp4, skip")
            continue
        lang = c["lang"] or "ru"
        name = names.get(c["channel"], c["streamer"])
        camp = publish.campaign_for(conf, c["channel"], c.get("source_id"))
        hook = custom.get(cid) or auto_title(name, json.loads(c["top_msgs"] or "[]"), lang)[0]
        src = d / "source.mp4"
        shutil.copy2(d / "raw.mp4", src)
        community = (c.get("source_id") or "").startswith("tw:")
        try:
            r = editor.make_clip([src], 0, c["clip_end"] - c["clip_start"], d, hook, f"twitch.tv/{c['channel']}",
                                 c["category"] or "", conf.get("whisper_model", "small"),
                                 burst_off=(c["burst_ts"] - c["clip_start"]) if not community else None, lang=lang,
                                 title_fn=lambda ph: None,
                                 banner=None if camp else (conf.get("banner") or {}).get(lang),
                                 ads=None if camp else (conf.get("ads") or {}).get(lang), react_cut=not community)
        except Exception as e:  # keep going, one broken clip must not stop the batch
            print(cid, "fail", str(e)[:120])
            continue
        finally:
            src.unlink(missing_ok=True)
        rel = lambda p: str(Path(p).relative_to(ROOT)).replace("\\", "/")
        db.update(con, "clips", cid, file_path=rel(r["file"]), cover_path=rel(r["cover"]), title=r["title"])
        publish.export(con, cid, actor="clip-qa")
        for f in (ROOT / "ВЫЛОЖИТЬ").glob(f"*/*#{cid}.*"):
            if not f.parent.name.startswith("✅"):
                f.unlink(missing_ok=True)
        done += 1
        print(cid, "->", r["title"], flush=True)
    db.log(con, "clip_ready", f"Главред заменил {done} слабых заголовков на цепляющие", "montage-director")


if __name__ == "__main__":
    main()
