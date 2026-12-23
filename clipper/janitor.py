"""Disk janitor: keeps free space above a floor so recording never stops at night.
Deletes only reproducible/unneeded files: rejected/failed clips, temp files, old raw cuts of clips that are
not in ВЫЛОЖИТЬ, downloaded sources. Finished approved clips are kept."""
import re
import shutil
import sqlite3
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def free_gb():
    return shutil.disk_usage(ROOT).free / 1e9


def clean(min_age_h=12):
    c = sqlite3.connect(ROOT / "data" / "company.db")
    keep = {int(m.group(1)) for f in ROOT.glob("ВЫЛОЖИТЬ/*/*.mp4") for m in [re.search(r"#(\d+)", f.stem)] if m}
    freed = 0

    def rm(p):
        nonlocal freed
        try:
            if p.exists():
                freed += p.stat().st_size
                p.unlink()
        except OSError:
            pass
    for pat in ("media/clips/*/source.mp4", "media/clips/*/loop_tmp.mp4", "media/clips/*/a.wav", "media/vod_dl/*",
                "media/tg_tmp/*"):
        for p in ROOT.glob(pat):
            if time.time() - p.stat().st_mtime > 1800:
                rm(p)
    for cid, ch, st, ts in c.execute("SELECT id, channel, status, created_at FROM clips"):
        d = ROOT / "media" / "clips" / f"{cid:05d}_{ch}"
        if st in ("rejected", "failed") and time.time() - (ts or 0) > 3600:
            rm(d / "raw.mp4"); rm(d / "clip.mp4")
        elif cid not in keep and time.time() - (ts or 0) > min_age_h * 3600 and                 (st != "approved" or min_age_h <= 2 or time.time() - (ts or 0) > 7 * 86400):
            rm(d / "raw.mp4")            # approved clips keep their raw cut 7 days (re-edits, new hooks)
    return freed


def run_if_needed(floor_gb=8):
    if free_gb() < floor_gb:
        f = clean(12)
        if free_gb() < floor_gb / 2:
            f += clean(2)
        return f
    return 0


def prune_done(keep_top=80):
    """Storage policy (owner: what is posted is not needed on the laptop; YouTube + Telegram are the cloud):
      1. posted / uploaded to YouTube and no longer in a posting queue -> delete its media files;
      2. approved, not in a queue, older than 6 h -> delete raw.mp4 (the finished clip stays);
      3. approved, not in a queue, older than 12 h and not among the best `keep_top` candidates -> delete the clip,
         status 'expired' (the curator would never pick it). DB rows (titles, texts, stats) are always kept."""
    import json
    c = sqlite3.connect(ROOT / "data" / "company.db")
    inq = {int(m.group(1)) for f in ROOT.glob("ВЫЛОЖИТЬ/*/*.mp4") if not f.parent.name.startswith("✅")
           for m in [re.search(r"#(\d+)$", f.stem)] if m}
    yt = set()
    for (v,) in c.execute("SELECT value FROM settings WHERE key LIKE 'yt_uploaded_%'"):
        yt |= {int(x) for x in json.loads(v or "{}")}
    freed = 0

    def rm(path):
        nonlocal freed
        try:
            if path.exists():
                freed += path.stat().st_size
                path.unlink()
        except OSError:
            pass
    now = time.time()
    rows = c.execute("SELECT id, channel, status, created_at, decided_at, score, emotion FROM clips").fetchall()
    approved = [r for r in rows if r[2] == "approved" and r[0] not in inq]
    best = {r[0] for r in sorted(approved, key=lambda r: -((r[6] or 0) * 1.0 + (r[5] or 0)))[:keep_top]}
    expired = []
    for cid, ch, st, ts, dec, sc, emo in rows:
        if cid in inq:
            continue
        d = ROOT / "media" / "clips" / f"{cid:05d}_{ch}"
        if (st == "published" or cid in yt) and now - (dec or ts or 0) > 3600:
            for n in ("clip.mp4", "raw.mp4", "source.mp4", "loop_tmp.mp4"):
                rm(d / n)
        elif st == "approved":
            if now - (ts or 0) > 6 * 3600:
                rm(d / "raw.mp4")
            if now - (ts or 0) > 12 * 3600 and cid not in best:
                rm(d / "clip.mp4")
                expired.append(cid)
    if expired:
        c.executemany("UPDATE clips SET status='expired' WHERE id=?", [(i,) for i in expired])
        c.commit()
    # export copies (exports/<lang>/<date>/<00123_channel>/clip.mp4): the folders and Telegram replaced them —
    # drop the video of every clip that is not in a posting queue and is posted / expired / rejected / failed
    gone = {r[0] for r in c.execute("SELECT id FROM clips WHERE status IN ('published','expired','rejected','failed')")}
    for f in ROOT.glob("exports/**/clip.mp4"):
        m = re.match(r"(\d{5})_", f.parent.name)
        if m and int(m.group(1)) not in inq and (int(m.group(1)) in gone or int(m.group(1)) in yt):
            rm(f)
    # 17.12 владелец: выложенное на компьютере не хранить. Слой с подписью — копия выложенного клипа
    for f in ROOT.glob("media/layered/*.mp4"):
        m = re.match(r"(\d+)_", f.name)
        if m and int(m.group(1)) not in inq and (int(m.group(1)) in gone or int(m.group(1)) in yt):
            rm(f)
    # рабочие папки OBSCURA: ролик выложен или брошен, исходники и черновые куски старше 3 суток не нужны
    for pat in ("media/obscura_cases/*/*", "media/obscura_news/*/*", "media/mix/*/*", "media/tg_tmp/*"):
        for f in ROOT.glob(pat):
            if f.is_file() and f.suffix not in (".json", ".md", ".txt") and now - f.stat().st_mtime > 3 * 86400:
                rm(f)
    return freed, len(expired)
