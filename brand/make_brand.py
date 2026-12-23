"""Brand pack: avatars (800x800) + YouTube banners (2560x1440) for Chat Went Crazy (US) and fun (RU)."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = Path(__file__).resolve().parent
IMPACT = "C:/Windows/Fonts/impact.ttf"
BOLD = "C:/Windows/Fonts/segoeuib.ttf"


def grad(w, h, top, bottom):
    im = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(im)
    for y in range(h):
        t = y / (h - 1)
        d.line([(0, y), (w, y)], fill=tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)))
    return im


def sun(im, cx, cy, r, c1, c2):
    """retro sunset disc with horizontal cut lines"""
    w, h = im.size
    disc = grad(2 * r, 2 * r, c1, c2)
    mask = Image.new("L", (2 * r, 2 * r), 0)
    md = ImageDraw.Draw(mask)
    md.ellipse([0, 0, 2 * r - 1, 2 * r - 1], fill=255)
    for i in range(6):
        y = int(r * 1.05 + i * r * 0.16)
        md.rectangle([0, y, 2 * r, y + int(r * 0.03 + i * r * 0.012)], fill=0)
    im.paste(disc, (cx - r, cy - r), mask)


def bubble(d, box, fill, outline, width):
    x0, y0, x1, y1 = box
    d.rounded_rectangle(box, radius=int((y1 - y0) * 0.28), fill=fill, outline=outline, width=width)
    tw = (x1 - x0) * 0.16
    tail = [(x0 + (x1 - x0) * 0.22, y1 - width), (x0 + (x1 - x0) * 0.22 + tw, y1 - width), (x0 + (x1 - x0) * 0.14, y1 + (y1 - y0) * 0.28)]
    d.polygon(tail, fill=fill)
    d.line([tail[1], tail[2], tail[0]], fill=outline, width=width)


def glow_text(im, xy, text, font, fill, glow, anchor="mm", rad=18):
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).text(xy, text, font=font, fill=glow, anchor=anchor)
    im.alpha_composite(layer.filter(ImageFilter.GaussianBlur(rad)))
    im.alpha_composite(layer.filter(ImageFilter.GaussianBlur(rad // 3)))
    ImageDraw.Draw(im).text(xy, text, font=font, fill=fill, anchor=anchor, stroke_width=4, stroke_fill=(20, 8, 40))


def avatar(name, line1, line2, top, bottom, accent):
    S = 800
    im = grad(S, S, top, bottom).convert("RGBA")
    sun(im, S // 2, int(S * 0.62), int(S * 0.36), (255, 214, 90), (255, 60, 150))
    d = ImageDraw.Draw(im)
    bubble(d, (90, 150, 710, 520), (18, 10, 36), accent, 14)
    glow_text(im, (S // 2, 290), line1, ImageFont.truetype(IMPACT, 190), (255, 255, 255), accent + (255,))
    glow_text(im, (S // 2, 430), line2, ImageFont.truetype(IMPACT, 96), (255, 230, 120), (255, 80, 160, 255), rad=12)
    # live dot
    d.ellipse([610, 175, 665, 230], fill=(255, 40, 70))
    im.convert("RGB").save(OUT / f"avatar_{name}.png")


def banner(name, title, sub, top, bottom, accent):
    W, H = 2560, 1440
    im = grad(W, H, top, bottom).convert("RGBA")
    sun(im, W // 2, int(H * 0.72), 520, (255, 214, 90), (255, 60, 150))
    d = ImageDraw.Draw(im)
    # perspective grid floor
    for i in range(-20, 21):
        d.line([(W // 2 + i * 40, int(H * 0.78)), (W // 2 + i * 260, H)], fill=accent + (120,), width=3)
    for j in range(8):
        y = int(H * 0.78 + (H * 0.22) * (j / 8) ** 1.7)
        d.line([(0, y), (W, y)], fill=accent + (120,), width=3)
    # safe area 1546x423 centered
    glow_text(im, (W // 2, 660), title, ImageFont.truetype(IMPACT, 190), (255, 255, 255), accent + (255,), rad=26)
    glow_text(im, (W // 2, 820), sub, ImageFont.truetype(BOLD, 50), (255, 236, 140), (255, 70, 150, 255), rad=14)
    im.convert("RGB").save(OUT / f"banner_{name}.png", quality=92)


if __name__ == "__main__":
    US = ((40, 10, 90), (255, 90, 140), (0, 230, 255))
    RU = ((60, 0, 40), (255, 120, 60), (255, 60, 200))
    avatar("us", "CHAT", "WENT CRAZY", *US)
    avatar("ru", "ЧАТ", "В ШОКЕ", *RU)
    banner("us", "CHAT WENT CRAZY", "GTA 6 STREAMER MOMENTS · NEW CLIPS DAILY", *US)
    banner("ru", "ЧАТ В ШОКЕ", "GTA 6 · БУСТЕР · ЭВЕЛОН · МОМЕНТЫ СТРИМОВ", *RU)
    print("ok")
