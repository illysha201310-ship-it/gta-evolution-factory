"""Motion Designer / Thumbnail Designer: the GTA Evolution visual identity, generated with Pillow.

Identity: 'Leonida sunset' — deep violet night -> magenta -> orange horizon, neon cyan accents,
film grain + scanlines, heavy condensed type, year badges, THEN (amber) | NOW (cyan) labels.
Original artwork only: no Rockstar logos or fonts.
"""
import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1920
FONTS = Path("C:/Windows/Fonts")
F_HEAD = str(FONTS / "impact.ttf")
F_BOLD = str(FONTS / "seguibl.ttf")
F_UI = str(FONTS / "bahnschrift.ttf")

THEN = (255, 176, 46)
NOW = (40, 230, 255)
PINK = (255, 46, 136)
WHITE = (255, 255, 255)


def font(path, size):
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


THEMES = {  # era palettes: (top, mid, low, sun, grid)
    "eighties": ((26, 10, 60), (255, 92, 190), (57, 213, 255), (255, 236, 150), (57, 213, 255)),
    "pixel": ((4, 20, 28), (10, 70, 70), (30, 160, 120), (200, 255, 160), (90, 255, 170)),
    "vhs": ((14, 6, 34), (120, 18, 92), (255, 110, 48), (255, 196, 92), (255, 46, 136)),
    "gold": ((30, 14, 8), (150, 70, 20), (255, 190, 90), (255, 240, 190), (255, 176, 46)),
    "modern": ((4, 10, 30), (20, 60, 140), (40, 230, 255), (220, 250, 255), (40, 230, 255)),
}


def theme_for(year):
    try:
        y = int(str(year)[:4])
    except (TypeError, ValueError):
        return "vhs"
    return "eighties" if y < 1995 and y > 1979 else "pixel" if y < 2000 else "vhs" if y < 2010 else "gold" if y < 2020 else "modern"


def gradient_bg(w, h, seed=0, theme="vhs"):
    rnd = random.Random(seed)
    img = Image.new("RGB", (w, h))
    top, mid, low, sun_c, grid_c = THEMES.get(theme, THEMES["vhs"])
    d = ImageDraw.Draw(img, "RGBA")
    for y in range(h):
        k = y / h
        if k < 0.62:
            a = k / 0.62
            c = tuple(int(top[i] + (mid[i] - top[i]) * a ** 1.6) for i in range(3))
        else:
            a = (k - 0.62) / 0.38
            c = tuple(int(mid[i] + (low[i] - mid[i]) * a ** 0.8) for i in range(3))
        d.line([(0, y), (w, y)], fill=c)
    # sun
    cx, cy, r = w // 2, int(h * 0.70), int(w * 0.36)
    for i in range(r, 0, -2):
        t = i / r
        d.ellipse([cx - i, cy - i, cx + i, cy + i], fill=(255, int(200 - 120 * t), int(90 - 60 * t), 18))
    if theme == "pixel":  # 1997 top-down era: blocky city grid seen from above instead of a sun
        cell = 54
        for gy in range(int(h * 0.35), h, cell):
            for gx in range(0, w, cell):
                if rnd.random() < 0.55:
                    shade_ = rnd.randint(30, 90)
                    d.rectangle([gx + 4, gy + 4, gx + cell - 4, gy + cell - 4], fill=(10, shade_, shade_ - 10, 255))
        for gx in range(0, w, cell * 3):
            d.rectangle([gx, int(h * 0.35), gx + 14, h], fill=(40, 40, 40, 255))
        return _grain(img, seed)
    d.ellipse([cx - r // 2, cy - r // 2, cx + r // 2, cy + r // 2], fill=sun_c + (255,))
    for k in range(9):  # retro sun slices
        yy = cy + k * 18 - 10
        d.rectangle([cx - r, yy, cx + r, yy + 4 + k], fill=mid + (255,))
    # skyline silhouette (procedural, generic city — not a real game asset)
    x = 0
    base = int(h * 0.74)
    while x < w:
        bw = rnd.randint(40, 110)
        bh = rnd.randint(80, 420) * (1.3 if rnd.random() < 0.15 else 1)
        d.rectangle([x, base - bh, x + bw, h], fill=(18, 6, 30, 255))
        for wy in range(int(base - bh + 14), base, 22):
            for wx in range(x + 8, x + bw - 8, 16):
                if rnd.random() < 0.35:
                    d.rectangle([wx, wy, wx + 6, wy + 9], fill=(255, 210, 120, rnd.randint(90, 200)))
        x += bw + rnd.randint(0, 6)
    d.rectangle([0, int(h * 0.80), w, h], fill=(10, 4, 20, 255))
    # neon grid floor in the era colour
    for i in range(-12, 13):
        d.line([(w // 2 + i * 30, int(h * 0.80)), (w // 2 + i * 220, h)], fill=grid_c + (90,), width=2)
    for j in range(12):
        yy = int(h * 0.80 + (j ** 1.8) * 4)
        d.line([(0, yy), (w, yy)], fill=grid_c + (70,), width=2)
    return _grain(img, seed)


def _palm(d, x, base, hgt):
    top = (x + 30, base - hgt)
    d.line([(x, base), top], fill=(10, 3, 18, 255), width=16)
    for ang in range(0, 360, 40):
        a = math.radians(ang)
        end = (top[0] + math.cos(a) * 150, top[1] + math.sin(a) * 60 + 50)
        mid = (top[0] + math.cos(a) * 80, top[1] - 20)
        d.line([top, mid, end], fill=(10, 3, 18, 255), width=12, joint="curve")


def _grain(img, seed):
    rnd = random.Random(seed + 7)
    noise = Image.effect_noise(img.size, 28).convert("L")
    img = Image.blend(img, Image.merge("RGB", (noise, noise, noise)), 0.06)
    d = ImageDraw.Draw(img, "RGBA")
    for y in range(0, img.size[1], 4):
        d.line([(0, y), (img.size[0], y)], fill=(0, 0, 0, 26))
    return img


def text_block(d, text, fnt, box_w, y, fill=WHITE, shadow=PINK, align="center", spacing=8, stroke=0):
    lines, cur = [], ""
    for word in text.split():
        trial = (cur + " " + word).strip()
        if d.textlength(trial, font=fnt) <= box_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    # no widow: a lone last word moves up a partner from the previous line
    if len(lines) > 1 and len(lines[-1].split()) == 1 and len(lines[-2].split()) > 1:
        head, last = lines[-2].rsplit(" ", 1)
        lines[-2], lines[-1] = head, last + " " + lines[-1]
    for ln in lines:
        tw = d.textlength(ln, font=fnt)
        x = (W - tw) / 2 if align == "center" else 70
        if shadow:
            d.text((x + 7, y + 7), ln, font=fnt, fill=shadow + (255,) if len(shadow) == 3 else shadow)
        d.text((x, y), ln, font=fnt, fill=fill, stroke_width=stroke, stroke_fill=(0, 0, 0))
        y += fnt.size + spacing
    return y


def pill(d, x, y, text, fnt, bg, fg=(10, 6, 20), pad=(26, 12), center=False):
    tw = d.textlength(text, font=fnt)
    w_ = tw + pad[0] * 2
    if center:
        x = (W - w_) / 2
    d.rounded_rectangle([x, y, x + w_, y + fnt.size + pad[1] * 2], radius=(fnt.size + pad[1] * 2) // 2, fill=bg)
    d.text((x + pad[0], y + pad[1] - fnt.size * 0.12), text, font=fnt, fill=fg)
    return x + w_


def card_layers(out_dir, idx, kicker="", headline="", sub="", year="", seed=0, theme=None):
    """Returns (bg_path [oversized for slow pan], fg_path [RGBA text layer])."""
    out_dir = Path(out_dir)
    theme = theme or theme_for(year)
    bg = gradient_bg(int(W * 1.1), int(H * 1.1), seed=seed, theme=theme)
    bg_p = out_dir / f"card{idx}_bg.png"
    bg.save(bg_p)
    fg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(fg)
    # readability scrims: behind the text block and behind the caption zone
    sc = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sc)
    for yy in range(300, 1280):
        a = int(120 * math.sin(math.pi * (yy - 300) / 980))
        sd.line([(0, yy), (W, yy)], fill=(8, 3, 18, a))
    for yy in range(1300, 1620):
        a = int(150 * math.sin(math.pi * (yy - 1300) / 320))
        sd.line([(0, yy), (W, yy)], fill=(8, 3, 18, a))
    fg = Image.alpha_composite(fg, sc)
    d = ImageDraw.Draw(fg)
    y = 360
    if kicker:
        pill(d, 0, y, kicker.upper(), font(F_UI, 46), NOW, center=True)
        y += 120
    if year:
        f = font(F_HEAD, 300)
        tw = d.textlength(year, font=f)
        d.text(((W - tw) / 2 + 10, y + 10), year, font=f, fill=PINK + (200,))
        d.text(((W - tw) / 2, y), year, font=f, fill=THEN)
        y += 330
    y = text_block(d, headline.upper(), font(F_HEAD, 112 if len(headline) < 28 else 92), W - 140, y, stroke=3)
    if sub:
        y += 30
        text_block(d, sub, font(F_BOLD, 58), W - 180, y, shadow=None, fill=(255, 235, 245))
    fg_p = out_dir / f"card{idx}_fg.png"
    fg.save(fg_p)
    return bg_p, fg_p


def label_overlay(out_path, labels):
    """labels: list of (text, y, color). Transparent full-frame overlay for clip/compare segments."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = font(F_UI, 50)
    for text, y, color in labels:
        pill(d, 40, y, text, f, color + (235,))
    if len(labels) == 2:  # compare divider with VS badge
        d.rectangle([0, H // 2 - 5, W, H // 2 + 5], fill=WHITE + (255,))
        d.ellipse([W // 2 - 70, H // 2 - 70, W // 2 + 70, H // 2 + 70], fill=PINK + (255,), outline=WHITE, width=6)
        fv = font(F_HEAD, 78)
        tw = d.textlength("VS", font=fv)
        d.text((W // 2 - tw / 2, H // 2 - 48), "VS", font=fv, fill=WHITE)
    img.save(out_path)
    return out_path


def brand_bug(out_path, text="GTA EVOLUTION"):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = font(F_UI, 34)
    pill(d, 0, 205, text, f, (10, 6, 20, 170), fg=WHITE, center=True)
    img.save(out_path)
    return out_path


def missing_shot_card(out_dir, idx, label, seed=0):
    return card_layers(out_dir, idx, kicker="НУЖНА ЗАПИСЬ", headline=label or "кадр не найден",
                       sub="Этот кадр должен быть записан (см. shot list)", seed=seed)


def thumbnail(out_path, frame_path, title):
    base = Image.open(frame_path).convert("RGB").resize((W, H))
    base = Image.blend(base, Image.new("RGB", (W, H), (20, 0, 30)), 0.25)
    d = ImageDraw.Draw(base)
    text_block(d, title.upper(), font(F_HEAD, 130), W - 120, 520, stroke=5)
    base.save(out_path, quality=92)
    return out_path
