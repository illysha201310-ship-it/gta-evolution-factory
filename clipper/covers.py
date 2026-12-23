"""Обложки в фирменном стиле: самый «живой» кадр клипа + крупный хук 2–5 слов + плашка стримера + наш бренд.
Кадр выбирается по максимальной резкости/контрасту среди 6 кандидатов (не мутный, не тёмный).
    python -m clipper.covers 644 [ещё id...]      -> media/clips/.../cover_brand.jpg
Используется: TikTok «Изменить обложку», YouTube thumbnails.set, пакеты в Telegram.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db  # noqa: E402

CYAN = (0, 230, 255)
YELLOW = (255, 226, 80)


def best_frame(video, out, dur):
    import cv2
    best, score = None, -1
    for k in range(6):
        t = dur * (0.15 + 0.13 * k)
        cap = cv2.VideoCapture(str(Path(video).relative_to(ROOT)) if str(video).startswith(str(ROOT)) else str(video))
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, fr = cap.read()
        cap.release()
        if not ok:
            continue
        g = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
        sharp = cv2.Laplacian(g, cv2.CV_64F).var()
        bright = g.mean()
        s = sharp * (1.0 if 60 < bright < 200 else 0.4)
        if s > score:
            best, score = fr, s
    if best is None:
        return False
    ok, buf = cv2.imencode(".jpg", best)              # imwrite can't handle Cyrillic paths on Windows
    Path(out).write_bytes(buf.tobytes())
    return ok


def hook_words(title):
    t = re.sub(r"#\w+|\|.*$|[^\w\s'!?-]", " ", title or "").strip()
    w = t.split()
    return " ".join(w[:5]).upper() if w else "CHAT WENT CRAZY"


def make(con, cid):
    from PIL import Image, ImageDraw, ImageFilter
    from factory.graphics import F_HEAD, PINK, W, H, font
    c = dict(con.execute("SELECT * FROM clips WHERE id=?", (cid,)).fetchone())
    video = ROOT / c["file_path"]
    out_dir = video.parent
    raw = out_dir / "cover_raw.jpg"
    if not best_frame(video, raw, float(c["duration"] or 20)):
        return None
    cp = json.loads(db.setting(con, f"copy_{cid}_shorts") or db.setting(con, f"copy_{cid}_tiktok") or "{}")
    hook = hook_words(cp.get("title") or c["title"])
    img = Image.open(raw).convert("RGB").resize((W, H))
    # darken bottom & top for legibility
    shade = Image.new("L", (W, H), 0)
    sd = ImageDraw.Draw(shade)
    for y in range(H):
        a = int(170 * max(0, (y - H * 0.55) / (H * 0.45)) + 120 * max(0, (H * 0.18 - y) / (H * 0.18)))
        sd.line([(0, y), (W, y)], fill=a)
    img = Image.composite(Image.new("RGB", (W, H), (10, 4, 24)), img, shade)
    d = ImageDraw.Draw(img)
    # hook text, wrapped, big
    f = font(F_HEAD, 128)
    lines, cur = [], ""
    for wd in hook.split():
        test = (cur + " " + wd).strip()
        if d.textlength(test, font=f) > W - 120 and cur:
            lines.append(cur)
            cur = wd
        else:
            cur = test
    lines.append(cur)
    y = int(H * 0.62)
    for i, ln in enumerate(lines[:3]):
        col = YELLOW if i == len(lines[:3]) - 1 else (255, 255, 255)
        glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(glow).text((W // 2, y), ln, font=f, fill=PINK + (255,), anchor="mm")
        img.paste(glow.filter(ImageFilter.GaussianBlur(16)), (0, 0), glow.filter(ImageFilter.GaussianBlur(16)))
        d = ImageDraw.Draw(img)
        d.text((W // 2, y), ln, font=f, fill=col, anchor="mm", stroke_width=7, stroke_fill=(10, 4, 24))
        y += 140
    # streamer tag top-left + brand top-right
    tag = (c["streamer"] or "").upper()
    if tag and tag not in ("MOMENT MAP", "TOP 5"):
        ft = font(F_HEAD, 64)
        tw = d.textlength(tag, font=ft)
        d.rounded_rectangle([50, 90, 50 + tw + 60, 190], 28, fill=PINK)
        d.text((80 + tw / 2, 140), tag, font=ft, fill=(255, 255, 255), anchor="mm")
    fb = font(F_HEAD, 46)
    if (c.get("source_id") or "").startswith(("mmap:", "compile:")):
        img.save(out_dir / "cover_brand.jpg", quality=92)
        raw.unlink(missing_ok=True)
        return out_dir / "cover_brand.jpg"
    d.rounded_rectangle([W - 380, 96, W - 50, 184], 24, fill=(18, 10, 36), outline=CYAN, width=5)
    d.text((W - 215, 140), "CHAT WENT CRAZY", font=fb, fill=(255, 255, 255), anchor="mm")
    out = out_dir / "cover_brand.jpg"
    img.save(out, quality=92)
    raw.unlink(missing_ok=True)
    return out


if __name__ == "__main__":
    con = db.init()
    for a in sys.argv[1:]:
        print(a, make(con, int(a)))
