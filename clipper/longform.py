"""Лонгер: длинные ролики 12–20 мин «ТОП-N моментов стримеров в GTA 6 за неделю» из самых просматриваемых клипов Twitch.

Зачем: монетизация YouTube = 1000 подписчиков + 4000 часов просмотра ДЛИННЫХ роликов (в разы реальнее, чем 10 млн
просмотров Shorts). Конкуренты так и растут: «Top 100 WTF & Funny Moments» — 817K, «15 Early Game Mistakes» — 2,7M.

Формат: интро-карточка → обратный отсчёт #N … #1 (держит досмотр), у каждого момента плашка «#k · стример»,
горизонталь 1920x1080, громкость выровнена, главы и кредиты стримеров в описании, своя обложка.
Рендер идёт с низким приоритетом и ЖДЁТ, пока запущена игра (Dota/CS) — ноут не фризит.

    python -m clipper.longform ru [--n 30] [--days 7] [--force]
"""
import argparse
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from PIL import Image, ImageDraw, ImageFilter, ImageFont  # noqa: E402

from clipper.vod import clip_game, top_clips  # noqa: E402

NOWIN = 0x08000000 if sys.platform == "win32" else 0
LOW = 0x00004000 if sys.platform == "win32" else 0          # BELOW_NORMAL_PRIORITY_CLASS
IMPACT, BOLD = "C:/Windows/Fonts/impact.ttf", "C:/Windows/Fonts/seguibl.ttf"
GAMES = ("dota2.exe", "cs2.exe", "valorant.exe", "r5apex.exe", "FortniteClient-Win64-Shipping.exe")
EXTRA = {"ru": ["mellstroy"], "en": [], "dota": []}                  # вирусный движок РУ-шортсов (5–6 млн у новых каналов)
TXT = {
    "ru": dict(title="ТОП-{n} МОМЕНТОВ СТРИМЕРОВ В GTA 6 😂 Эвелон, Ликс, Фрейм Теймер ({d})",
               card="ТОП-{n} МОМЕНТОВ", sub="СТРИМЕРЫ В GTA 6 · {d}", thumb="ТОП-{n}\nМОМЕНТОВ GTA 6",
               desc="Самые смешные и жёсткие моменты стримеров в GTA 6 за неделю. Подпишись — каждую неделю новый топ!",
               credit="Все моменты — со стримов на Twitch:", folder="🇷🇺 RU — Лонги (топы недели)"),
    "en": dict(title="TOP {n} FUNNIEST GTA 6 STREAMER MOMENTS OF THE WEEK 😂 ({d})",
               card="TOP {n} MOMENTS", sub="STREAMERS IN GTA 6 · {d}", thumb="TOP {n}\nGTA 6 MOMENTS",
               desc="The funniest and craziest GTA 6 streamer moments of the week. Subscribe for a new top every week!",
               credit="All moments are from Twitch streams:", folder="🇺🇸 EN — Long (weekly tops)"),
    "dota": dict(title="ТОП-{n} МОМЕНТОВ ДОТЫ ЗА НЕДЕЛЮ 🔥 Nix, Старый Бог, ZXCURSED, Лизок ({d})",
                 card="ТОП-{n} ДОТЫ", sub="ЛУЧШИЕ КАТКИ И МОМЕНТЫ НЕДЕЛИ · {d}", thumb="ТОП-{n}\nМОМЕНТОВ ДОТЫ",
                 desc="Лучшие катки, камбэки и легендарные моменты Dota 2 со стримов топ-стримеров СНГ за неделю. Подпишись — новый топ каждую неделю!",
                 credit="Все моменты — со стримов на Twitch:", folder="🎮 DOTA — Лонги (топ недели)"),
}


def game_running():
    out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, creationflags=NOWIN).stdout.decode("cp866", "replace").lower()
    return any(g.lower() in out for g in GAMES)


def sh(args):
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=NOWIN | LOW)
    if p.returncode:
        raise RuntimeError(p.stderr[-800:])
    return p


def streamers(lang):
    conf = json.loads((ROOT / "clipper" / "config.json").read_text(encoding="utf-8"))
    if lang == "dota":
        return {c["login"]: c["name"] for c in conf["channels"] if c.get("game") == "Dota 2"}
    names = {c["login"]: c["name"] for c in conf["channels"] if c.get("lang") == lang and not c.get("game")}
    for x in EXTRA[lang]:
        names.setdefault(x, x.capitalize())
    return names


def collect(lang, days, n):
    names = streamers(lang)
    rng = "7d" if days <= 7 else "30d"

    def one(login):
        try:
            return [dict(c, login=login, name=names[login]) for c in top_clips(login, 12, rng) if c["dur"] >= 8]
        except Exception:
            return []
    with ThreadPoolExecutor(8) as ex:
        pool = sorted((c for lst in ex.map(one, names) for c in lst), key=lambda c: -c["views"])
    picked, per = [], {}
    for c in pool:                                  # проверка категории — только GTA, не Just Chatting
        if len(picked) >= n:
            break
        if per.get(c["login"], 0) >= max(3, n // 6):
            continue
        if ("Dota 2" if lang == "dota" else "Grand Theft Auto") not in " ".join(clip_game(c["url"])):
            continue
        picked.append(c)
        per[c["login"]] = per.get(c["login"], 0) + 1
    return picked


def plate(path, k, name):
    """плашка «#k · стример» слева сверху (PIL: drawtext в нашем ffmpeg падает)"""
    im = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    f1, f2 = ImageFont.truetype(IMPACT, 96), ImageFont.truetype(BOLD, 46)
    w1 = d.textlength(f"#{k}", font=f1)
    w2 = d.textlength(name, font=f2)
    d.rounded_rectangle((40, 40, 40 + w1 + w2 + 90, 170), 22, fill=(10, 8, 20, 200))
    d.text((70, 105), f"#{k}", font=f1, fill=(255, 210, 40), anchor="lm")
    d.text((70 + w1 + 30, 108), name, font=f2, fill=(255, 255, 255), anchor="lm")
    im.save(path)


def card(path, big, sub):
    im = Image.new("RGB", (1920, 1080), (8, 6, 18))
    d = ImageDraw.Draw(im)
    for y in range(1080):
        t = (y / 1080) ** 1.7
        d.line([(0, y), (1920, y)], fill=(int(8 + 140 * t), int(6 + 10 * t), int(18 + 80 * t)))
    d.text((960, 470), big, font=ImageFont.truetype(IMPACT, 190), fill=(255, 200, 40), anchor="mm",
           stroke_width=8, stroke_fill=(0, 0, 0))
    d.text((960, 660), sub, font=ImageFont.truetype(BOLD, 64), fill=(255, 255, 255), anchor="mm",
           stroke_width=3, stroke_fill=(0, 0, 0))
    im.save(path)


def thumb(path, frame, text):
    im = Image.open(frame).convert("RGB").resize((1280, 720))
    im = Image.blend(im, Image.new("RGB", im.size, (0, 0, 0)), 0.25)
    d = ImageDraw.Draw(im)
    y = 330
    for i, line in enumerate(text.split("\n")):
        d.text((60, y + i * 175 - 120), line, font=ImageFont.truetype(IMPACT, 160 if i == 0 else 120),
               fill=(255, 215, 40) if i == 0 else (255, 255, 255), stroke_width=10, stroke_fill=(0, 0, 0))
    im.save(path, quality=92)


ENC = ["-c:v", "h264_nvenc", "-preset", "p5", "-cq", "21", "-r", "30", "-pix_fmt", "yuv420p",
       "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2"]


def build(lang, n=30, days=7, force=False, max_min=14.5):
    while not force and game_running():
        print("игра запущена — жду, чтобы не фризить ноут")
        time.sleep(120)
    t = TXT[lang]
    d = datetime.now().strftime("%d.%m")
    run = ROOT / "media" / "longform" / f"{lang}_{datetime.now():%Y%m%d_%H%M}"
    raw = run / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    from company import db
    con = db.init()
    used = set(json.loads(db.setting(con, f"longform_used_{lang}") or "[]"))
    clips = [c for c in collect(lang, days, n + 15) if c["id"] not in used]     # без повторов между лонгами
    keep, tot = [], 0.0
    for c in clips:                                 # без подтверждения телефона YouTube не берёт ролики > 15 мин
        if len(keep) >= n or tot + c["dur"] > max_min * 60 - 15:
            continue
        keep.append(c)
        tot += c["dur"]
    clips = keep
    if len(clips) < 10:
        raise RuntimeError(f"мало клипов GTA ({len(clips)}) — лонг не собираем")
    n = len(clips)
    order = list(reversed(clips))                   # обратный отсчёт: #N … #1 (лучший в конце держит досмотр)
    segs, chapters, tcur = [], [], 0.0
    card(run / "intro.png", t["card"].format(n=n), t["sub"].format(d=d))
    sh(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-t", "3.2", "-i", str(run / "intro.png"),
        "-i", str(ROOT / "media" / "sfx" / "riser.wav"), "-filter_complex",
        "[0:v]scale=1920:1080,fade=t=in:d=0.3,setsar=1[v];[1:a]atrim=0:3.2,apad,atrim=0:3.2,volume=0.6[a]",
        "-map", "[v]", "-map", "[a]", *ENC, str(run / "s000.mp4")])
    segs.append(run / "s000.mp4")
    chapters.append((0.0, "Intro" if lang == "en" else "Начало"))
    tcur = 3.2
    for i, c in enumerate(order):
        k = n - i
        src = raw / f"{c['id']}.mp4"
        if not src.exists():
            try:
                sh([sys.executable, "-m", "yt_dlp", "-q", "--no-warnings", "-f", "best[height<=1080]", "-o", str(src), c["url"]])
            except Exception as e:
                print("skip", c["url"], str(e)[:120])
                continue
        plate(run / f"p{k}.png", k, c["name"])
        out = run / f"s{k:03d}x.mp4"
        sh(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-loop", "1", "-i", str(run / f"p{k}.png"), "-filter_complex",
            "[0:v]scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30[b];"
            "[1:v]format=rgba,fade=t=out:st=3.5:d=0.5:alpha=1[p];[b][p]overlay=0:0:shortest=1[v];"
            "[0:a]loudnorm=I=-14:TP=-1.5:LRA=11[a]",
            "-map", "[v]", "-map", "[a]", *ENC, str(out)])
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)],
                                   capture_output=True, text=True, creationflags=NOWIN).stdout.strip() or 0)
        chapters.append((tcur, f"#{k} {c['name']} — {c['title'][:60]}"))
        segs.append(out)
        tcur += dur
    (run / "list.txt").write_text("".join(f"file '{p.name}'\n" for p in segs), encoding="utf-8")
    final = run / "final.mp4"
    sh(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(run / "list.txt"), "-c", "copy",
        "-movflags", "+faststart", str(final)])
    # обложка: кадр лучшего момента (#1)
    sh(["ffmpeg", "-y", "-v", "error", "-ss", "3", "-i", str(segs[-1]), "-frames:v", "1", str(run / "frame.jpg")])
    thumb(run / "thumb.jpg", run / "frame.jpg", t["thumb"].format(n=n))
    fmt = lambda s: f"{int(s // 60)}:{int(s % 60):02d}"
    credits = sorted({(c["name"], c["login"]) for c in clips})
    desc = "\n".join([t["desc"], "", *[f"{fmt(s)} {name}" for s, name in chapters], "", t["credit"],
                      *[f"• {nm} — twitch.tv/{lg}" for nm, lg in credits], "", "#gta6 #gtavi #twitch"])
    title = t["title"].format(n=n, d=d)[:100]
    tags = "gta 6, gta vi, " + ", ".join(nm.lower() for nm, _ in credits[:10]) + (", гта 6, нарезки, приколы" if lang == "ru" else ", funny moments, twitch")
    meta = {"title": title, "desc": desc, "tags": tags, "file": str(final), "thumb": str(run / "thumb.jpg"),
            "minutes": round(tcur / 60, 1), "clips": n}
    (run / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    q = ROOT / "ВЫЛОЖИТЬ" / t["folder"]
    q.mkdir(exist_ok=True)
    base = q / f"{datetime.now():%Y%m%d} — {title[:60].replace('/', ' ')}"
    import shutil
    shutil.copy(final, f"{base}.mp4")
    shutil.copy(run / "thumb.jpg", f"{base}.jpg")
    Path(f"{base}.txt").write_text(f"НАЗВАНИЕ (Title):\n{title}\n\nОПИСАНИЕ (Description):\n{desc}\n\nТЕГИ (поле «Теги» в YouTube):\n{tags}\n",
                                   encoding="utf-8")
    db.set_setting(con, f"longform_used_{lang}", json.dumps(sorted(used | {c["id"] for c in clips})[-500:]))
    print(json.dumps(meta, ensure_ascii=False))
    return meta


SLOT = {"ru": "ru2", "en": "us3", "dota": "dota1"}                    # лонги — на каналы, где Shorts уже набирают (подписки с Shorts)
HOUR = {"ru": (18, 30), "en": (23, 30), "dota": (19, 0)}              # прайм: РУ вечер / США после обеда (по Германии)


def upload(meta, lang):
    code = "ru" if lang == "dota" else lang
    """загрузить лонг отложкой на ближайший прайм (1 лонг в день на канал, отдельно от лимита Shorts)"""
    from datetime import timedelta
    from zoneinfo import ZoneInfo
    from googleapiclient.http import MediaFileUpload
    from company import db
    from clipper.youtube_agent import api
    con = db.init()
    slot = SLOT[lang]
    tz = ZoneInfo("Europe/Berlin")
    last = float(db.setting(con, f"longform_last_{slot}") or 0)
    now = datetime.now(tz)
    h, m = HOUR[lang]
    at = now.replace(hour=h, minute=m, second=0, microsecond=0)
    while at < now + timedelta(hours=1) or at.timestamp() < last + 20 * 3600:
        at += timedelta(days=1)
    from clipper.promo import add as _promo
    meta["desc"] = _promo(con, slot, meta["desc"], code)
    body = {"snippet": {"title": meta["title"], "description": meta["desc"], "tags": [x.strip() for x in meta["tags"].split(",")][:15],
                        "categoryId": "20", "defaultLanguage": code, "defaultAudioLanguage": code},
            "status": {"privacyStatus": "private", "publishAt": at.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ"),
                       "selfDeclaredMadeForKids": False}}
    yt = api(slot)
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(meta["file"], chunksize=8 * 1024 * 1024, resumable=True))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    try:
        yt.thumbnails().set(videoId=resp["id"], media_body=MediaFileUpload(meta["thumb"], mimetype="image/jpeg")).execute()
    except Exception as e:
        print("обложка:", str(e)[:100])
    db.set_setting(con, f"longform_last_{slot}", str(at.timestamp()))
    db.log(con, "published", f"Лонгер: «{meta['title'][:60]}» ({meta['minutes']} мин) → {slot}, выйдет {at:%d.%m %H:%M} по Германии", "longform")
    print("uploaded", resp["id"], at)
    return resp["id"]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("lang", choices=["ru", "en", "dota"])
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--upload", action="store_true")
    a = ap.parse_args()
    meta = build(a.lang, a.n, a.days, a.force)
    if a.upload:
        upload(meta, a.lang)
