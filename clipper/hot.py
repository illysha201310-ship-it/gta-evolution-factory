"""Горячая тема → Short 15–25 с для OBSCURA со своей анимацией (без чужих кадров и стоков).
Сценарий пишется по проверенным источникам: каждая фраза должна быть в источнике, сомнительное говорим вслух.

    python -m clipper.hot data/hot/<файл>.json            собрать
    python -m clipper.hot data/hot/<файл>.json --upload   собрать и поставить на ближайшие слоты раньше остальных
"""
import argparse
import json
import math
import subprocess
import sys
import time
from pathlib import Path

import random

from PIL import Image, ImageChops, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db  # noqa: E402

W, H, FPS = 1080, 1920, 20
BG, INK, DIM, RED, GRN, BLU = (8, 8, 10), (246, 244, 238), (150, 150, 158), (255, 52, 52), (96, 224, 150), (255, 214, 10)
YEL = (255, 214, 10)
EMO = "C:/Windows/Fonts/seguiemj.ttf"
_F, _G = {}, []
OUT = ROOT / "media" / "obscura_hot"


def font(size, bold=True, name=None):
    k = (int(size), bold, name)
    if k not in _F:
        _F[k] = ImageFont.truetype(name or "C:/Windows/Fonts/" + ("ariblk.ttf" if bold == "black" else "seguisb.ttf" if bold else "segoeui.ttf"), int(size))
    return _F[k]


def grain(i):
    """живое зерно плёнки: без него чёрный фон выглядит как пустой экран"""
    if not _G:
        for _ in range(6):
            n = Image.effect_noise((W // 2, H // 2), 46).point(lambda v: max(0, v - 128) // 5)
            _G.append(Image.merge("RGB", (n, n, n)).resize((W, H)))
    return _G[i % 6]


def backdrop():
    """почти чёрный фон с тёплым светом в центре и виньеткой"""
    im = Image.new("RGB", (9, 16))
    for y in range(16):
        for x in range(9):
            k = max(0.0, 1 - math.hypot((x - 4) / 6, (y - 7) / 9))
            im.putpixel((x, y), (int(8 + 30 * k), int(8 + 22 * k), int(10 + 20 * k)))
    return im.resize((W, H), Image.BICUBIC)


def ease(x):
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def wrap(d, text, f, width):
    lines, cur = [], ""
    for w in text.split():
        if cur and d.textlength(cur + " " + w, font=f) > width:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    return lines + [cur]


def tag(d, text):
    if text:
        f = font(32)
        w = d.textlength(text, font=f)
        d.rounded_rectangle((60, 300, 96 + w, 358), 12, fill=(38, 40, 52))
        d.text((78, 307), text, font=f, fill=DIM)


def chat(d, t, s):
    """переписка: сообщения появляются по очереди, ввод печатается"""
    d.rectangle((0, 400, W, 510), fill=(24, 24, 28))
    d.ellipse((60, 425, 120, 485), fill=GRN)
    d.text((145, 425), s.get("name", "AI assistant"), font=font(42), fill=INK)
    y, f = 570, font(66, False)
    for m in s["msgs"]:
        a = t - m.get("at", 0)
        if a < 0:
            break
        me = m["who"] == "me"
        text = m["text"][:max(1, int(a * m.get("speed", 38)))] if me else m["text"]
        lines = wrap(d, text, f, 770)
        w, h = max(d.textlength(x, font=f) for x in lines) + 72, len(lines) * 78 + 52
        dx = int((1 - ease(a / .18)) * (90 if me else -90))
        x0 = W - 60 - w + dx if me else 60 + dx
        hot = m.get("hot")
        d.rounded_rectangle((x0, y, x0 + w, y + h), 34, fill=(58, 58, 66) if me else (150, 20, 26) if hot else (30, 30, 36),
                            outline=RED if hot and math.sin(t * 9) > 0 else None, width=5)
        for i, x in enumerate(lines):
            d.text((x0 + 36, y + 18 + i * 78), x, font=f, fill=INK)
        y += h + 34


def pin(d, t, s):
    """телефон сзади: экрана не видно, двигается только палец; код проявляется ниже"""
    x, y = 340 + int(6 * math.sin(t * 2)), 390
    d.rounded_rectangle((x, y, x + 400, y + 780), 62, fill=(58, 62, 78), outline=(104, 110, 132), width=6)
    d.rounded_rectangle((x + 36, y + 36, x + 190, y + 190), 40, fill=(40, 43, 56))
    for a, b in ((78, 78), (148, 78), (78, 148)):
        d.ellipse((x + a - 28, y + b - 28, x + a + 28, y + b + 28), fill=(16, 17, 24), outline=(104, 110, 132), width=4)
    spots, k = [(40, 420), (90, 560), (10, 640), (80, 450), (40, 520)], t * 1.7
    i, u = int(k) % 4, ease((k % 1) * 2)
    tx = x + 372 + spots[i][0] * (1 - u) + spots[i + 1][0] * u
    ty = y + spots[i][1] * (1 - u) + spots[i + 1][1] * u
    d.line((tx + 30, ty + 20, W + 60, ty + 330), fill=(214, 164, 132), width=124)
    d.ellipse((tx - 34, ty - 46, tx + 92, ty + 80), fill=(226, 178, 146))
    d.line((x + 372, ty, tx - 60, ty), fill=RED, width=4)
    for r in (70, 96):
        d.ellipse((tx + 28 - r, ty + 16 - r, tx + 28 + r, ty + 16 + r), outline=RED, width=4)
    for j, n in enumerate(s.get("code", "7294")):
        bx, on = 210 + j * 172, t > s.get("from", .5) + j * .42
        d.rounded_rectangle((bx, 1205, bx + 146, 1375), 22, fill=(26, 60, 42) if on else (28, 30, 40), outline=GRN if on else (70, 74, 92), width=5)
        g = n if on else str(int(t * 23 + j * 7) % 10)
        f = font(112)
        d.text((bx + 73 - d.textlength(g, font=f) / 2, 1207), g, font=f, fill=GRN if on else (92, 96, 114))


def score(d, t, s):
    """крупное число и отметки: сколько раз получилось"""
    f, big = font(330), s["big"]
    k = ease(t / .3)
    d.text((W / 2 - d.textlength(big, font=f) / 2, 400 + (1 - k) * 60), big, font=f, fill=INK)
    n, ok = s.get("n", 5), s.get("ok", 4)
    for i in range(n):
        x, on = W / 2 + (i - (n - 1) / 2) * 165, t > .2 + i * .22
        c = (44, 47, 60) if not on else GRN if i < ok else RED
        d.ellipse((x - 58, 900, x + 58, 1016), fill=c)
        if on and i < ok:
            d.line((x - 26, 958, x - 6, 982, x + 30, 934), fill=BG, width=14, joint="curve")
        elif on:
            d.line((x - 24, 934, x + 24, 982), fill=BG, width=14)
            d.line((x + 24, 934, x - 24, 982), fill=BG, width=14)
    f = font(52, False)
    for i, x in enumerate(wrap(d, s.get("sub", ""), f, 860)):
        d.text((W / 2 - d.textlength(x, font=f) / 2, 1090 + i * 70), x, font=f, fill=DIM)


def quote(d, t, s):
    """цитата проявляется по словам; снизу кто и где сказал"""
    f = font(s.get("size", 84))
    lines, shown, y = wrap(d, s["text"], f, 900), int(t * s.get("speed", 7)) + 2, s.get("y", 520)
    d.rectangle((60, y + 14, 72, y + len(lines) * (f.size + 24) - 10), fill=RED)
    hot = [w.lower() for w in s.get("hot", [])]
    for ln in lines:
        x = 110
        for w in ln.split():
            if shown > 0:
                d.text((x, y), w, font=f, fill=RED if w.lower().strip('.,!?"“”') in hot else INK)
            shown -= 1
            x += d.textlength(w + " ", font=f)
        y += f.size + 24
    if t > .5:
        for i, x in enumerate(wrap(d, s.get("by", ""), font(42, False), 880)):
            d.text((110, y + 34 + i * 56), x, font=font(42, False), fill=DIM)


def leash(d, t, s):
    """огромный робот держит поводок, на другом конце человек"""
    b, e = math.sin(t * 2.2) * 10, (255, 72, 72) if s.get("red", True) else BLU
    d.ellipse((-200, 1130, 1280, 1560), fill=(22, 26, 50))
    z = 1 + .05 * ease(t / 3)
    X, Y = lambda v: 360 + (v - 360) * z, lambda v: 900 + (v - 900) * z + b * .4
    d.rounded_rectangle((X(110), Y(690), X(590), Y(1270)), 60, fill=(66, 72, 94))
    d.rounded_rectangle((X(250), Y(790), X(450), Y(900)), 20, fill=(40, 44, 60))
    for i in range(3):
        d.ellipse((X(285 + i * 55), Y(830), X(313 + i * 55), Y(858)), fill=e if int(t * 4) % 3 == i else (84, 60, 70))
    d.rounded_rectangle((X(170), Y(330), X(530), Y(640)), 80, fill=(86, 93, 120))
    d.rectangle((X(320), Y(630), X(380), Y(700)), fill=(50, 54, 72))
    d.rounded_rectangle((X(215), Y(420), X(485), Y(540)), 46, fill=(15, 16, 23))
    lx = 14 * math.sin(t * 1.3) + 12
    for q in (290, 410):
        d.ellipse((X(q - 26) + lx, Y(454), X(q + 26) + lx, Y(506)), fill=e)
    d.line((X(350), Y(330), X(350), Y(270)), fill=(86, 93, 120), width=12)
    d.ellipse((X(330), Y(240), X(370), Y(280)), fill=e)
    hx, hy = X(700), Y(800) + b * 1.6
    d.line((X(575), Y(760), X(650), Y(900), hx, hy), fill=(86, 93, 120), width=62, joint="curve")
    d.ellipse((hx - 46, hy - 46, hx + 46, hy + 46), fill=(110, 118, 148))
    px, py = 860, 1120
    pts = [(hx + (px - hx) * k / 14, hy + (py - 8 - hy) * k / 14 + math.sin(math.pi * k / 14) * (70 + b * 2)) for k in range(15)]
    d.line(pts, fill=RED, width=9, joint="curve")
    skin, body = (226, 178, 146), (92, 148, 255)
    d.rounded_rectangle((px - 66, py + 14, px + 66, py + 210), 46, fill=body)
    d.line((px - 50, py + 190, px - 96, py + 290, px + 10, py + 290), fill=(44, 56, 92), width=46, joint="curve")
    d.line((px + 40, py + 190, px + 100, py + 290, px + 30, py + 292), fill=(54, 68, 110), width=46, joint="curve")
    d.ellipse((px - 58, py - 124, px + 58, py - 4), fill=skin)
    d.pieslice((px - 62, py - 132, px + 62, py - 10), 180, 360, fill=(52, 38, 34))
    d.rectangle((px - 42, py - 12, px + 42, py + 14), fill=RED)
    d.ellipse((px - 12, py + 6, px + 12, py + 32), fill=(255, 208, 92))
    for q in (-20, 22):
        d.ellipse((px + q - 6, py - 62, px + q + 6, py - 50), fill=(20, 20, 26))


def slam(d, t, s):
    """крупные слова врезаются по одному, главное слово в красной плашке; сверху живой значок"""
    size, gap = s.get("size", 150), s.get("gap", .17)
    f, words = font(size, "black"), s["text"].split()
    hot = [w.lower() for w in s.get("hot", [])]
    lines, ln = [], []
    for w in words:
        if ln and d.textlength(" ".join(ln + [w]).upper(), font=f) > 960:
            lines.append(ln)
            ln = []
        ln.append(w)
    lines.append(ln)
    lh = int(size * 1.12)
    y = s.get("y", 960) - len(lines) * lh // 2
    if s.get("emoji"):
        a = ease(t / .28)
        k = (1 + .25 * math.sin(a * math.pi)) * a
        sz = max(8, int(s.get("esize", 300) * k) // 8 * 8)
        ef = font(sz, name=EMO)
        e = s["emoji"]
        d.text((W / 2 - d.textlength(e, font=ef) / 2 + 10 * math.sin(t * 2.1), y - 60 - sz + 14 * math.sin(t * 3.3)), e, font=ef, embedded_color=True)
    n = 0
    for ln in lines:
        tw = d.textlength(" ".join(ln).upper(), font=f)
        x = W / 2 - tw / 2
        for w in ln:
            W_ = w.upper()
            ww, a = d.textlength(W_, font=f), t - n * gap
            if a >= 0:
                k = 1 + .45 * (1 - ease(a / .13))
                fz = font(max(8, int(size * k) // 4 * 4), "black")
                cw, cx, cy = d.textlength(W_, font=fz), x + ww / 2, y + lh / 2
                if w.lower().strip('.,!?"“”:') in hot:
                    d.rectangle((cx - cw / 2 - 16, cy - fz.size * .62, cx + cw / 2 + 16, cy + fz.size * .62), fill=RED)
                    col = INK
                else:
                    col = YEL if s.get("yellow") else INK
                d.text((cx - cw / 2, cy - fz.size * .72), W_, font=fz, fill=col, stroke_width=8, stroke_fill=(0, 0, 0))
            x += ww + d.textlength(" ", font=f)
            n += 1
        y += lh
    if s.get("by") and t > .4:
        bf = font(40, False)
        for i, x in enumerate(wrap(d, s["by"], bf, 900)):
            d.text((W / 2 - d.textlength(x, font=bf) / 2, y + 40 + i * 54), x, font=bf, fill=DIM)


SCENES = {"slam": slam, "chat": chat, "pin": pin, "score": score, "quote": quote, "leash": leash}


def scene(s, path, sec=7.0):
    """сцена → mp4 (кадры рисуем сами и отдаём в ffmpeg)"""
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                          "-r", "30", "-c:v", "h264_nvenc", "-preset", "p4", "-cq", "19", "-pix_fmt", "yuv420p", str(path)], stdin=subprocess.PIPE)
    bg, rnd = backdrop(), random.Random(s.get("text", "") + s.get("voice", ""))
    hits = [0.0] + [i * s.get("gap", .17) for i, w in enumerate(s.get("text", "").split()) if w.lower().strip('.,!?"“”:') in
                    [h.lower() for h in s.get("hot", [])]]
    for i in range(int(sec * FPS)):
        tt = i / FPS
        im = bg.copy()
        d = ImageDraw.Draw(im)
        SCENES[s["kind"]](d, tt + s.get("skip", 0), s)
        tag(d, s.get("tag"))
        # камера: медленный наезд + толчок на каждом главном слове + дрожь после удара
        last = max([h for h in hits if h <= tt] or [0.0])
        bump = .045 * math.exp(-(tt - last) * 9)
        z = 1 + .06 * ease(tt / max(sec, 1)) + bump
        sx, sy = (rnd.uniform(-1, 1) * 900 * bump, rnd.uniform(-1, 1) * 900 * bump) if s.get("shake", True) else (0, 0)
        cw, ch = W / z, H / z
        x0, y0 = (W - cw) / 2 + sx, (H - ch) / 2 + sy
        im = im.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch))).resize((W, H), Image.BILINEAR)
        if tt < .14:                                   # вход сцены: вспышка и сдвиг цвета, как склейка в монтаже
            r_, g_, b_ = im.split()
            im = Image.merge("RGB", (ImageChops.offset(r_, 14, 0), g_, ImageChops.offset(b_, -14, 0)))
            if tt < .07:
                im = Image.blend(im, Image.new("RGB", (W, H), (255, 255, 255)), .45)
        im = ImageChops.add(im, grain(i))
        p.stdin.write(im.tobytes())
    p.stdin.close()
    if p.wait():
        raise RuntimeError("ffmpeg: сцена не записалась")


def build(item):
    from factory.render import render
    out = OUT / item["key"]
    out.mkdir(parents=True, exist_ok=True)
    segs = []
    for i, s in enumerate(item["segments"]):
        f = out / f"scene{i}.mp4"
        scene(s, f, s.get("sec", 7))
        segs.append({"type": "clip", "src": str(f.relative_to(ROOT)), "in": 0, "fill": True, "voice": s["voice"], "min_sec": s.get("min", 1.6)})
    return render({"title": item["title"], "lang": "en", "voice": "en-US-AndrewNeural", "brand": "OBSCURA", "music": None, "segments": segs}, out)


def queue(con, item, res):
    meta = [m for m in json.loads(db.setting(con, "obscura_shorts") or "[]") if not (m.get("hot") == item["key"] and not m.get("uploaded"))]
    if any(m.get("hot") == item["key"] for m in meta):
        return print("уже загружен:", item["key"])
    f = Path(res["file"])
    meta.append({"hot": item["key"], "news": True, "headline": item["title"], "hook": item["title"], "score": 300 + time.time() / 1e9,
                 "desc": item["desc"] + "\n\nSources: " + ", ".join(item["sources"]) + "\nAnimation and narration made by OBSCURA.\n\n" + item["tags"],
                 "file": str(f.relative_to(ROOT)) if f.is_absolute() else str(f), "created": time.time()})
    db.set_setting(con, "obscura_shorts", json.dumps(meta, ensure_ascii=False))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--upload", action="store_true")
    a = ap.parse_args()
    from clipper.longform import game_running
    if game_running():
        sys.exit("идёт игра, рендер позже")
    con = db.init()
    for it in json.loads(Path(a.file).read_text(encoding="utf-8")):
        r = build(it)
        print(it["key"], r["duration"], "с", r["file"], flush=True)
        if a.upload:
            queue(con, it, r)
    if a.upload:
        from clipper.obscura_shorts import upload
        upload(con)
