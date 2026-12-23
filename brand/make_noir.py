"""Miami-noir brand: black, palm silhouettes, hot pink→orange gradient lettering (not the synthwave sunset)."""
import math
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = Path(__file__).resolve().parent
IMPACT = "C:/Windows/Fonts/impact.ttf"
BOLD = "C:/Windows/Fonts/segoeuib.ttf"
PINK, ORANGE, CYAN = (255, 40, 140), (255, 150, 40), (0, 225, 235)


def palm(d, x, base, h, s=1.0, col=(0, 0, 0)):
    """silhouette palm: curved trunk + fronds"""
    pts = []
    for i in range(21):
        t = i / 20
        pts.append((x + math.sin(t * 1.4) * 40 * s, base - t * h))
    for i in range(len(pts) - 1):
        w = int(22 * s * (1 - i / 30))
        d.line([pts[i], pts[i + 1]], fill=col, width=max(6, w))
    tx, ty = pts[-1]
    for ang in range(0, 360, 36):
        a = math.radians(ang)
        L = 170 * s
        end = (tx + math.cos(a) * L, ty + math.sin(a) * L * 0.55 + 40 * s)
        mid = (tx + math.cos(a) * L * 0.5, ty + math.sin(a) * L * 0.25 - 25 * s)
        d.polygon([(tx, ty), mid, end, (mid[0], mid[1] + 18 * s)], fill=col)


def grad_text(size, text, font, c1, c2):
    W, H = size
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).text((W // 2, H // 2), text, font=font, fill=255, anchor="mm")
    g = Image.new("RGB", size)
    gd = ImageDraw.Draw(g)
    for y in range(H):
        t = y / max(1, H - 1)
        gd.line([(0, y), (W, y)], fill=tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3)))
    out = Image.new("RGBA", size, (0, 0, 0, 0))
    out.paste(g, (0, 0), mask)
    return out, mask


def glow(base, mask, col, rad):
    g = Image.new("RGBA", base.size, col + (0,))
    g.putalpha(mask.filter(ImageFilter.GaussianBlur(rad)))
    base.alpha_composite(g)


def bg(W, H):
    im = Image.new("RGBA", (W, H), (6, 4, 14, 255))
    d = ImageDraw.Draw(im)
    for y in range(H):                                   # smooth dark → magenta haze
        t = max(0.0, (y - H * 0.35) / (H * 0.65)) ** 1.6
        d.line([(0, y), (W, y)], fill=(int(6 + 150 * t), int(4 + 8 * t), int(14 + 90 * t), 255))
    return im


def avatar(name, l1, l2):
    S = 800
    im = bg(S, S)
    d = ImageDraw.Draw(im)
    palm(d, 120, S + 40, 620, 1.0, (0, 0, 0))
    palm(d, 690, S + 60, 560, 0.9, (0, 0, 0))
    txt, m = grad_text((S, S), l1, ImageFont.truetype(IMPACT, 420), PINK, ORANGE)
    glow(im, m, PINK, 30)
    ImageDraw.Draw(im).text((S // 2, S // 2), l1, font=ImageFont.truetype(IMPACT, 420), fill=(255, 255, 255), anchor="mm",
                            stroke_width=7, stroke_fill=(255, 255, 255))
    im.alpha_composite(txt)
    if l2:
        ImageDraw.Draw(im).text((S // 2, 650), l2, font=ImageFont.truetype(IMPACT, 90), fill=CYAN, anchor="mm",
                                stroke_width=5, stroke_fill=(0, 0, 0))
    im.convert("RGB").save(OUT / f"avatar_{name}.png")


def banner(name, title, sub):
    W, H = 2560, 1440
    im = bg(W, H)
    d = ImageDraw.Draw(im)
    for x, s in ((260, 1.4), (520, 1.0), (2050, 1.2), (2330, 1.5)):
        palm(d, x, H + 80, 900 * s, s, (0, 0, 0))
    txt, m = grad_text((W, H), title, ImageFont.truetype(IMPACT, 210), PINK, ORANGE)
    glow(im, m, PINK, 40)
    ImageDraw.Draw(im).text((W // 2, H // 2), title, font=ImageFont.truetype(IMPACT, 210), fill=(255, 255, 255),
                            anchor="mm", stroke_width=6, stroke_fill=(255, 255, 255))
    im.alpha_composite(txt)
    ImageDraw.Draw(im).text((W // 2, H // 2 + 160), sub, font=ImageFont.truetype(BOLD, 58), fill=CYAN, anchor="mm",
                            stroke_width=3, stroke_fill=(0, 0, 0))
    im.convert("RGB").save(OUT / f"banner_{name}.png", quality=92)


if __name__ == "__main__":
    name, l1, l2, title, sub = sys.argv[1:6]
    if len(sys.argv) > 7:
        PINK = tuple(int(sys.argv[6][i:i + 2], 16) for i in (0, 2, 4))
        ORANGE = tuple(int(sys.argv[7][i:i + 2], 16) for i in (0, 2, 4))
        globals().update(PINK=PINK, ORANGE=ORANGE)
    avatar(name, l1, l2)
    banner(name, title, sub)
    print("ok")
