"""Change the burned-in title of a FINISHED clip when its raw cut is gone (janitor cleaned it): the old title
area is found in the clip's saved overlay.png, covered with a fresh title plate, and the clip is re-encoded.
    python -m clipper.patch_title "37=Kai met the WEIRDEST guy in GTA 6" ["194=..."]
    python -m clipper.patch_title --manual        (all hooks from copy_manual.json whose raw.mp4 is gone)
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db  # noqa: E402
from clipper import editor, publish  # noqa: E402

W, H = 1080, 1920
BOX = (10, 6, 20, 255)


def title_band(ov):
    """(top, bottom, cam) of the old title area in overlay.png."""
    a = np.array(Image.open(ov).convert("RGBA"))
    alpha, rgb = a[:, :, 3], a[:, :, :3]
    # cam layout: a full-width white seam line with the title box centred on it
    white_rows = [y for y in range(200, H - 400) if alpha[y, 5] > 200 and alpha[y, W - 5] > 200 and rgb[y, 5].min() > 230]
    if white_rows:
        seam = int(np.median(white_rows))
        col = alpha[:, 60] > 120
        top = seam
        while top > 0 and col[top - 1]:
            top -= 1
        bot = seam
        while bot < H - 1 and col[bot + 1]:
            bot += 1
        return top, bot, True
    # full-frame layout: the title text is the lowest opaque band in the upper part
    rows = (alpha[: H // 2, 60:W - 60] > 60).sum(axis=1) > 8
    bands, y = [], 0
    while y < len(rows):
        if rows[y]:
            s = y
            while y < len(rows) and rows[y]:
                y += 1
            bands.append((s, y))
        y += 1
    merged = []
    for b in bands:                         # lines of one title are a few px apart
        if merged and b[0] - merged[-1][1] < 30:
            merged[-1] = (merged[-1][0], b[1])
        else:
            merged.append(b)
    big = [b for b in merged if b[1] - b[0] > 40]
    if not big:
        return None
    return big[-1][0], big[-1][1], False


def plate(path, title, band, cam):
    title = editor.no_emoji(title).upper()
    top, bot, _ = band
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = editor.font(editor.F_HEAD, (78 if len(title) < 30 else 64) if cam else (88 if len(title) < 26 else 74))
    lines, cur = 1, ""
    for word in title.split():
        trial = (cur + " " + word).strip()
        if d.textlength(trial, font=f) > W - 120 and cur:
            lines, cur = lines + 1, word
        else:
            cur = trial
    block = lines * (f.size + 8)
    mid = (top + bot) // 2
    y = mid - block // 2
    d.rounded_rectangle([34, min(top - 6, y - 20), W - 34, max(bot + 6, y + block + 12)], radius=26, fill=BOX)
    editor.text_block(d, title, f, W - 120, y, stroke=3)
    img.save(path)


def patch(con, cid, title):
    c = dict(con.execute("SELECT * FROM clips WHERE id=?", (cid,)).fetchone())
    d = ROOT / "media" / "clips" / f"{cid:05d}_{c['channel']}"
    clip, ov = d / "clip.mp4", d / "overlay.png"
    if not (clip.exists() and ov.exists()):
        return f"{cid}: нет clip/overlay"
    band = title_band(ov)
    if not band:
        return f"{cid}: не нашёл старый заголовок"
    pl, tmp = d / "plate.png", d / "clip_patched.mp4"
    plate(pl, title, band, band[2])
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(clip), "-i", str(pl), "-filter_complex",
                    "[0:v][1:v]overlay=0:0[v]", "-map", "[v]", "-map", "0:a?", "-c:v", "h264_nvenc", "-preset", "p6", "-cq", "19",
                    "-maxrate", "12M", "-bufsize", "24M", "-c:a", "copy", "-movflags", "+faststart", str(tmp)], check=True)
    for f in (ROOT / "ВЫЛОЖИТЬ").glob(f"*/*#{cid}.*"):
        if not f.parent.name.startswith("✅"):
            f.unlink(missing_ok=True)
    tmp.replace(clip)
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", "1.5", "-i", str(clip), "-frames:v", "1",
                    "-q:v", "3", str(d / "cover.jpg")])
    db.update(con, "clips", cid, title=title)
    publish.export(con, cid, actor="clip-qa")
    return f"{cid}: ✔ {title}"


def main():
    con = db.init()
    if "--manual" in sys.argv:
        man = json.loads((ROOT / "clipper" / "copy_manual.json").read_text(encoding="utf-8"))
        jobs = []
        for k, v in man.items():
            if k.isdigit() and v.get("hook"):
                ch = con.execute("SELECT channel, title FROM clips WHERE id=?", (int(k),)).fetchone()
                if ch and ch[1] != v["hook"] and not (ROOT / "media" / "clips" / f"{int(k):05d}_{ch[0]}" / "raw.mp4").exists():
                    jobs.append((int(k), v["hook"]))
    else:
        jobs = [(int(a.split("=", 1)[0]), a.split("=", 1)[1]) for a in sys.argv[1:] if "=" in a]
    for cid, t in jobs:
        try:
            print(patch(con, cid, t), flush=True)
        except Exception as e:
            print(cid, "fail", str(e)[:150], flush=True)
    db.log(con, "clip_ready", f"Копирайтер обновил заголовки на {len(jobs)} готовых роликах", "copywriter")


if __name__ == "__main__":
    main()
