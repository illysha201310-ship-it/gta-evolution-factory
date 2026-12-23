"""«Вырезка-доказательство»: карточка в стиле газетной/журнальной вырезки с ДОСЛОВНЫМ заголовком источника,
названием издания и датой (цитата с указанием источника — §51 UrhG / fair use; чужой дизайн и фото не копируем).
Ключевая фраза подсвечена маркером. Вертикаль 1080x1920 (Shorts) или горизонталь 1920x1080 (лонги)."""
import random
import textwrap
from PIL import Image, ImageDraw, ImageFilter, ImageFont

SERIF = "C:/Windows/Fonts/georgiab.ttf"
SERIF_R = "C:/Windows/Fonts/georgia.ttf"
SANS = "C:/Windows/Fonts/segoeuib.ttf"


def _font(p, s):
    try:
        return ImageFont.truetype(p, s)
    except OSError:
        return ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", s)


def make(out, source, headline, date="", highlight="", vertical=True, kicker="SOURCE"):
    W, H = (1080, 1920) if vertical else (1920, 1080)
    bg = Image.new("RGB", (W, H), (10, 8, 14))
    d0 = ImageDraw.Draw(bg)
    for y in range(H):                                       # тёмный фон с багровым отсветом
        t = y / H
        d0.line([(0, y), (W, y)], fill=(int(10 + 40 * t), 8, int(14 + 20 * t)))
    pw = int(W * (0.86 if vertical else 0.62))
    rnd = random.Random(hash(headline) & 0xFFFF)
    fh = _font(SERIF, 64 if vertical else 58)
    lines = textwrap.wrap(headline, width=24 if vertical else 34)[:6]
    ph = 210 + len(lines) * (fh.size + 18) + 110
    paper = Image.new("RGB", (pw, ph), (238, 232, 218))
    pd = ImageDraw.Draw(paper)
    for _ in range(1400):                                    # бумажная фактура
        x, y = rnd.randrange(pw), rnd.randrange(ph)
        c = rnd.randint(205, 232)
        pd.point((x, y), fill=(c, c - 4, c - 14))
    pd.text((40, 34), source.upper(), font=_font(SERIF, 46), fill=(20, 20, 20))
    if date:
        pd.text((pw - 40, 46), date, font=_font(SERIF_R, 30), fill=(70, 70, 70), anchor="ra")
    pd.line([(40, 104), (pw - 40, 104)], fill=(30, 30, 30), width=3)
    pd.line([(40, 112), (pw - 40, 112)], fill=(30, 30, 30), width=1)
    y = 150
    hl = (highlight or "").lower()
    for ln in lines:
        if hl and any(w and w in ln.lower() for w in hl.split()[:3]):
            tw = pd.textlength(ln, font=fh)
            pd.rectangle((34, y + 6, 46 + tw, y + fh.size + 10), fill=(255, 226, 90))   # маркер
        pd.text((40, y), ln, font=fh, fill=(15, 15, 15))
        y += fh.size + 18
    pd.text((40, ph - 70), "quoted for commentary — source: " + source, font=_font(SERIF_R, 26), fill=(90, 90, 90))
    # рваный край + лёгкий поворот + тень
    mask = Image.new("L", (pw, ph), 255)
    md = ImageDraw.Draw(mask)
    for x in range(0, pw, 6):
        md.rectangle((x, ph - rnd.randint(0, 9), x + 6, ph), fill=0)
        md.rectangle((x, 0, x + 6, rnd.randint(0, 7)), fill=0)
    paper.putalpha(mask)
    ang = rnd.uniform(-3.5, 3.5)
    paper = paper.rotate(ang, expand=True, resample=Image.BICUBIC)
    shadow = Image.new("RGBA", paper.size, (0, 0, 0, 0))
    shadow.paste((0, 0, 0, 160), mask=paper.split()[3])
    shadow = shadow.filter(ImageFilter.GaussianBlur(18))
    canvas = bg.convert("RGBA")
    px, py = (W - paper.width) // 2, int(H * (0.30 if vertical else 0.18))
    canvas.alpha_composite(shadow, (px + 14, py + 22))
    canvas.alpha_composite(paper, (px, py))
    dk = ImageDraw.Draw(canvas)
    kf = _font(SANS, 40 if vertical else 34)
    dk.rounded_rectangle((60, py - 110, 60 + dk.textlength(kicker, font=kf) + 48, py - 44), 14, fill=(208, 16, 47))
    dk.text((84, py - 104), kicker, font=kf, fill=(255, 255, 255))
    canvas.convert("RGB").save(out, quality=94)
    return out
