"""Generates the channel kit: avatars, YouTube banner and a profile guide for RU TikTok, US TikTok, EN YouTube Shorts.
    python -m clipper.profiles"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from factory.graphics import F_HEAD, F_UI, font  # noqa: E402

OUT = ROOT / "ВЫЛОЖИТЬ" / "0 — СОЗДАТЬ ПРОФИЛИ (сначала это)"


def bubble_avatar(path, line1, line2, accent, size=800):
    img = Image.new("RGB", (size, size), (14, 8, 28))
    d = ImageDraw.Draw(img, "RGBA")
    for r in range(size, 0, -8):                                   # glow
        a = int(90 * (1 - r / size))
        d.ellipse([size / 2 - r / 1.6, size / 2 - r / 1.6, size / 2 + r / 1.6, size / 2 + r / 1.6], fill=accent + (a,))
    # chat bubble exploding
    d.rounded_rectangle([110, 190, 690, 560], radius=70, fill=(255, 255, 255))
    d.polygon([(220, 540), (200, 650), (330, 555)], fill=(255, 255, 255))
    for i, (x, y) in enumerate([(90, 140), (700, 160), (640, 620), (80, 560), (720, 420)]):
        d.regular_polygon((x, y, 34 - i * 3), 4 + i, fill=accent + (255,))
    f1 = font(F_HEAD, 150 if len(line1) <= 5 else 118)
    f2 = font(F_HEAD, 92)
    for txt, f, y, col in ((line1, f1, 225, (14, 8, 28)), (line2, f2, 400, accent)):
        w = d.textlength(txt, font=f)
        d.text(((size - w) / 2, y), txt, font=f, fill=col)
    img.save(path)


def yt_banner(path, title, sub, accent):
    W, H = 2560, 1440
    img = Image.new("RGB", (W, H), (14, 8, 28))
    d = ImageDraw.Draw(img, "RGBA")
    for x in range(0, W, 6):
        d.line([(x, 0), (x, H)], fill=(int(30 + 60 * x / W), 10, int(60 + 80 * (1 - x / W))))
    for i in range(40):
        d.rounded_rectangle([80 + i * 63, 300 + (i * 37) % 700, 80 + i * 63 + 50, 330 + (i * 37) % 700], radius=10,
                            fill=accent + (40,))
    img = img.filter(ImageFilter.GaussianBlur(2))
    d = ImageDraw.Draw(img, "RGBA")
    # safe area for all devices: 1546x423 centred
    f = font(F_HEAD, 210)
    w = d.textlength(title, font=f)
    d.text(((W - w) / 2 + 8, 520 + 8), title, font=f, fill=(255, 46, 136, 200))
    d.text(((W - w) / 2, 520), title, font=f, fill=(255, 255, 255))
    f2 = font(F_UI, 64)
    w = d.textlength(sub, font=f2)
    d.text(((W - w) / 2, 760), sub, font=f2, fill=accent)
    img.save(path)


GUIDE = """ЖУРНАЛ ПРОФИЛЕЙ — что создать и как оформить
(3 профиля. Каждый — на отдельную почту. Картинки лежат рядом.)

════════ 1) 🇷🇺 TikTok — РУССКИЙ ════════
Название профиля:  Чат Взорвался
Ник (@):           @chat.vzorvalsya   (запасные: @chatvzorvalsya, @chat_vzorvalsya_tv)
Аватар:            avatar_RU_TikTok.png
Описание (bio, до 80 символов):
   Лучшие угары твич-стримеров 🔥 Злой · Эвелон · Строго · каждый день
Ссылка в профиле:  пока пусто (появится после 1000 подписчиков)
Настройки:         НИЧЕГО менять не нужно — оставь обычный «Личный аккаунт» (отдельного «аккаунта автора»
                   в TikTok больше нет; «Бизнес-аккаунт» НЕ включай — в нём урезана музыка).
Сюда идут ролики:  только папка «🇷🇺 RU — TikTok». В них реклама Playerok → при загрузке
                   включай «Раскрытие контента → Реклама бренда».

════════ 2) 🇺🇸 TikTok — АМЕРИКАНСКИЙ ════════
Название профиля:  Chat Went Crazy
Ник (@):           @chatwentcrazy     (запасные: @chatwentcrazy.tv, @chat.went.crazy)
Аватар:            avatar_EN_TikTok.png
Описание (bio):
   Streamers' wildest moments 😭 Kai Cenat · Lacy · CaseOh · daily clips
Настройки:         НИЧЕГО менять не нужно — обычный «Личный аккаунт». Бизнес-аккаунт не включай.
                   Язык приложения можно поставить English. Аудиторию соберут английские ролики и хэштеги.
Сюда идут ролики:  только папка «🇺🇸 EN — TikTok». Ролики Kai Cenat / Lacy / SypherPK приносят деньги
                   через Content Rewards — ссылку на пост сдавай в кампанию (ссылка в .txt).

════════ 3) 🇺🇸 YouTube Shorts — АНГЛИЙСКИЙ ════════
Название канала:   Chat Went Crazy
Псевдоним (@):     @ChatWentCrazyClips
Аватар:            avatar_EN_YouTube.png        Баннер: banner_EN_YouTube.png (2560×1440)
Описание канала:
   The funniest and wildest live-stream moments, picked by how hard chat and the streamer reacted.
   Kai Cenat, Lacy, CaseOh, xQc, Asmongold and more — new Shorts every day.
   All clips credit the original streamer. Not affiliated with any streamer or Rockstar Games.
Настройки:         Настройки канала → Основные → Страна: Германия. «Для детей»: НЕТ.
                   При загрузке: «Платная реклама» не нужна (в EN-роликах рекламы нет).
Сюда идут ролики:  только папка «🇺🇸 EN — YouTube Shorts».

════════ ПРАВИЛА, ЧТОБЫ НЕ ЗАБАНИЛИ ════════
• Первые 3 дня: по 1–2 ролика в день на профиль, дальше до 3–4. Не заливай одно и то же на два профиля.
• Не накручивай и не покупай подписчиков — платформы это видят и режут охват.
• Всегда оставляй в описании ссылку на стримера (она уже в .txt).
• Попросишь у стримера разрешение на нарезки — шаблоны в docs/CONTENT_LAUNCH_PLAN.md.
"""


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    bubble_avatar(OUT / "avatar_RU_TikTok.png", "ЧАТ", "ВЗОРВАЛСЯ", (255, 176, 46))
    bubble_avatar(OUT / "avatar_EN_TikTok.png", "CHAT", "WENT CRAZY", (40, 230, 255))
    bubble_avatar(OUT / "avatar_EN_YouTube.png", "CHAT", "WENT CRAZY", (255, 46, 136))
    yt_banner(OUT / "banner_EN_YouTube.png", "CHAT WENT CRAZY", "the wildest stream moments · new Shorts daily",
              (40, 230, 255))
    (OUT / "ПРОФИЛИ — как создать.txt").write_text(GUIDE, encoding="utf-8")
    print("ok", OUT)


if __name__ == "__main__":
    main()
