"""Лонг-история (замена «ТОП-30»): один герой → смысловой монтаж → обложка с лицом. БЕЗ ИИ-голоса.

Почему не «ТОП-N»: первые подборки набрали 1–2 просмотра — мешанина стримеров, чёрные экраны, меню, случайная обложка.
Как теперь: клипы героя за 30 дней → брак картинки выкидываем → расшифровка речи → Claude-редактор решает, что оставить,
порядок, подписи, самый сильный момент для первых секунд, название и текст обложки (только по расшифровке, без выдумок)
→ холодное открытие → история с подписями → обложка: крупное лицо + 2 строки.

    python -m clipper.story dota|ru|en|cwc [--upload] [--force]
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont  # noqa: E402

from clipper.longform import LOW, NOWIN, game_running, sh  # noqa: E402
from clipper.vod import clip_game, top_clips  # noqa: E402
from company import db  # noqa: E402

IMPACT, BOLD = "C:/Windows/Fonts/impact.ttf", "C:/Windows/Fonts/seguibl.ttf"
ENC = ["-c:v", "h264_nvenc", "-preset", "p5", "-cq", "25", "-maxrate", "7M", "-bufsize", "14M", "-r", "30", "-pix_fmt", "yuv420p",
       "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2"]
MAX_MIN, MIN_MIN, NEED_GB = 14.3, 5.0, 8                 # неподтверждённые каналы: ролик < 15 мин; запас места на диске

PLAN = {  # ключ: слот, язык, игра, герои (первый с достаточным запасом клипов), время выхода по Германии
    "dota": dict(slot="dota1", lang="ru", game="Dota 2", heroes=["nix", "stray228"], at=(19, 0)),
    "ru": dict(slot="ru2", lang="ru", game="Grand Theft Auto", heroes=["frametamer666", "evelone2004", "dmitry_lixxx", "bratishkinoff"], at=(18, 30)),
    "en": dict(slot="us3", lang="en", game="Grand Theft Auto", heroes=["lacy", "yourragegaming", "sypherpk"], at=(23, 30)),
    "cwc": dict(slot="en2", lang="en", game="Grand Theft Auto", heroes=["xqc", "caseoh_", "jynxzi"], at=(22, 0)),
}


def names():
    conf = json.loads((ROOT / "clipper" / "config.json").read_text(encoding="utf-8"))
    return {c["login"]: c["name"] for c in conf["channels"]}


def gather(login, game, used):
    """клипы героя за 30 дней: только нужная игра, без повторов прошлых лонгов"""
    pool = [c for c in top_clips(login, 45, "30d") if c["dur"] >= 12 and c["id"] not in used]
    with ThreadPoolExecutor(5) as ex:
        ok = list(ex.map(lambda c: game in " ".join(clip_game(c["url"])), pool))
    return [c for c, o in zip(pool, ok) if o]


def frames(path, n=8):
    cap = cv2.VideoCapture(str(path))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
    out = []
    for i in range(n):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(total * (i + 0.5) / n))
        ok, fr = cap.read()
        if ok:
            out.append(fr)
    cap.release()
    return out


def picture_ok(fr):
    """брак: чёрный/белый/плоский экран больше чем в трети кадров или картинка почти не меняется (меню, заставка)"""
    if len(fr) < 4:
        return False
    g = [cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (160, 90)).astype(np.float32) for f in fr]
    flat = sum(1 for x in g if x.std() < 20 or x.mean() < 16 or x.mean() > 225)
    move = np.median([np.abs(a - b).mean() for a, b in zip(g, g[1:])])
    return flat <= len(g) // 3 and move > 7


def face_det():
    src = ROOT / "clipper" / "models" / "face_detection_yunet_2023mar.onnx"
    asc = Path("C:/GTAEvolution/yunet.onnx")               # OpenCV не открывает кириллический путь
    if not asc.exists():
        shutil.copy(src, asc)
    return cv2.FaceDetectorYN.create(str(asc), "", (640, 360), 0.75, 0.3, 50)


EDITOR = """Ты — редактор YouTube-канала. Из клипов одного стримера ({name}, игра: {game}) собери ролик-ИСТОРИЮ на языке: {lang_name}.
Даны клипы: id, длина, просмотры, расшифровка речи с секундами. Расшифровка автоматическая, местами с ошибками.

Сделай:
1. drop — id клипов, где нет развязки, непонятно без контекста, только реклама/донаты/ставки/казино, чужая музыка или чужой ролик
   на экране, оскорбления по национальности, секс-темы. Не жалей слабые: лучше 7 минут сильного, чем 14 минут каши.
2. order — порядок оставшихся: второй по силе момент в начале, дальше чередуй напряжение и смех, самый сильный — последним.
   К каждому caption до 6 слов: интрига, НЕ пересказ развязки.
3. teaser — самый цепляющий кусок 5–8 секунд из последнего клипа для первых секунд ролика (id, start, end), без развязки.
4. title — до 65 знаков: конкретная интрига с именем {name}, без капса целиком и без «ТОП-N». Только то, что реально есть в клипах.
5. thumb — 2 строки для обложки, 1–3 слова каждая, дополняют название, а не повторяют его.
6. desc — 2 предложения описания.
Ничего не выдумывай: ни чисел, ни событий, которых нет в расшифровке.
Верни ТОЛЬКО JSON: {{"drop":[...],"order":[{{"id":"...","caption":"..."}}],"teaser":{{"id":"...","start":0,"end":7}},"title":"...","thumb":["...","..."],"desc":"..."}}

КЛИПЫ:
{clips}"""


def edit_plan(name, game, lang, clips):
    from company import runtimes
    txt = "\n".join(f"[{c['id']}] {int(c['dur'])} c, {c['views']} просм.: {c['text'][:1100] or '(речи почти нет)'}" for c in clips)
    last = ""
    for _ in range(2):
        r = runtimes.run_claude_cli(EDITOR.format(name=name, game=game, lang_name="русский" if lang == "ru" else "английский (US)", clips=txt),
                                    tier="balanced", timeout=420)
        m = re.search(r"\{.*\}", r.text or "", re.S)
        try:
            p = json.loads(m.group(0))
            ids = {c["id"] for c in clips}
            p["order"] = [o for o in p["order"] if str(o["id"]) in ids]
            if len(p["order"]) >= 4 and p["title"] and len(p["thumb"]) >= 1:
                return p
            last = "план слишком короткий"
        except Exception as e:
            last = f"{e} {r.error[:120]}"
    raise RuntimeError(f"редактор не дал план: {last}")


def wrap(d, text, font, width):
    out, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if d.textlength(t, font=font) > width and cur:
            out.append(cur)
            cur = w
        else:
            cur = t
    return out + [cur]


def plate(path, text):
    im = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    f = ImageFont.truetype(BOLD, 54)
    lines = wrap(d, text, f, 900)[:2]
    w = max(d.textlength(x, font=f) for x in lines)
    d.rounded_rectangle((48, 48, 48 + w + 72, 48 + 34 + 68 * len(lines)), 16, fill=(10, 8, 18, 215))
    d.rectangle((48, 60, 58, 36 + 34 + 68 * len(lines)), fill=(255, 190, 40))
    for i, x in enumerate(lines):
        d.text((84, 62 + i * 68), x, font=f, fill=(255, 255, 255))
    im.save(path)


def thumbnail(path, shots, det, lines):
    """крупное живое лицо справа + игровой фон + 2 строки слева; текст никогда не ложится на лицо"""
    best, bg, bg_s = None, None, -1
    for fr in shots:
        h, w = fr.shape[:2]
        k = 640 / w
        small = cv2.resize(fr, (640, int(h * k)))
        det.setInputSize((small.shape[1], small.shape[0]))
        _, fs = det.detect(small)
        for f in (fs if fs is not None else []):
            x, y, fw, fh = [v / k for v in f[:4]]
            if fw < 45:
                continue
            crop = fr[int(max(0, y)):int(y + fh), int(max(0, x)):int(x + fw)]
            if crop.size == 0:
                continue
            mouth = abs(float(f[11] + f[13]) / 2 - float(f[9])) / max(1.0, float(f[3]))      # нос–рот: открытый рот = эмоция
            s = fw * (0.6 + mouth) * min(1.0, cv2.Laplacian(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var() / 120 + 0.3)
            if best is None or s > best[0]:
                best = (s, fr, x, y, fw, fh)
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        cs = hsv[..., 1].mean() + small.std()
        if cs > bg_s:
            bg, bg_s = fr, cs
    W, H = 1280, 720
    pil = lambda a: Image.fromarray(cv2.cvtColor(a, cv2.COLOR_BGR2RGB))
    im = pil(bg).resize((W, H)).filter(ImageFilter.GaussianBlur(5))
    im = ImageEnhance.Color(ImageEnhance.Brightness(im).enhance(0.55)).enhance(1.5)
    if best:
        _, fr, x, y, fw, fh = best
        side = fh * 2.0
        cx, cy = x + fw / 2, y + fh * 0.52
        hh, ww = fr.shape[:2]
        x0, y0 = int(max(0, min(ww - side, cx - side / 2))), int(max(0, min(hh - side, cy - side / 2)))
        face = pil(fr[y0:int(y0 + side), x0:int(x0 + side)]).resize((H, H), Image.LANCZOS)
        face = ImageEnhance.Contrast(ImageEnhance.Color(face).enhance(1.25)).enhance(1.12).filter(ImageFilter.UnsharpMask(3, 120, 2))
        mask = Image.new("L", (H, H), 255)
        md = ImageDraw.Draw(mask)
        for i in range(90):
            md.line([(i, 0), (i, H)], fill=int(255 * i / 90))
        im.paste(face, (W - H, 0), mask)
    d = ImageDraw.Draw(im)
    maxw = (W - H if best else W) - 10
    y = 150
    for i, ln in enumerate([x.upper() for x in lines[:2]]):
        size = 190
        while size > 70 and d.textlength(ln, font=ImageFont.truetype(IMPACT, size)) > maxw:
            size -= 4
        f = ImageFont.truetype(IMPACT, size)
        d.text((36, y), ln, font=f, fill=(255, 214, 40) if i == 0 else (255, 255, 255), stroke_width=9, stroke_fill=(0, 0, 0))
        y += size + 40
    im.save(path, quality=93)
    return bool(best)


def dur_of(p):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                                capture_output=True, text=True, creationflags=NOWIN).stdout.strip() or 0)


def build(key, force=False):
    while not force and game_running():
        time.sleep(120)
    if shutil.disk_usage("C:/").free / 1e9 < NEED_GB:
        raise RuntimeError("мало места на диске — лонг не собираем")
    pl, nm, con = PLAN[key], names(), db.init()
    used = set(json.loads(db.setting(con, f"story_used_{key}") or "[]"))
    last = db.setting(con, f"story_hero_{key}") or ""
    heroes = sorted(pl["heroes"], key=lambda h: h == last)           # не один и тот же герой подряд
    hero, pool = None, []
    for h in heroes:
        pool = gather(h, pl["game"], used)
        if sum(c["dur"] for c in pool) >= (MIN_MIN + 2) * 60:
            hero = h
            break
    if not hero:
        raise RuntimeError("ни у одного героя нет запаса свежих клипов")
    run = ROOT / "media" / "story" / f"{key}_{datetime.now():%Y%m%d_%H%M}"
    work = run / "work"
    work.mkdir(parents=True, exist_ok=True)
    print(f"{key}: герой {hero}, клипов {len(pool)}", flush=True)
    from clipper import editor
    hold = db.setting(con, "kill_switch")
    db.set_setting(con, "kill_switch", "on")               # канал ~11 Мбит/с: на время скачивания запись эфиров на паузе
    try:
        def dl(c):
            try:
                sh([sys.executable, "-m", "yt_dlp", "-q", "--no-warnings", "-f", "best[height<=720]/best", "-o", str(work / f"{c['id']}.mp4"), c["url"]])
            except Exception as e:
                print("  не скачался", c["id"], str(e)[:100], flush=True)
        tot, want = 0.0, []
        for c in pool:
            if tot < 20 * 60:
                want.append(c)
                tot += c["dur"]
        with ThreadPoolExecutor(3) as ex:
            list(ex.map(dl, want))
        pool = want
        print(f"  скачано {len(list(work.glob('*.mp4')))}", flush=True)
    finally:
        db.set_setting(con, "kill_switch", hold if hold == "on" else "off")
    good, shots = [], []
    tot = 0.0
    for c in pool:
        if tot > 22 * 60:
            break
        src = work / f"{c['id']}.mp4"
        try:
            if not src.exists():
                continue
            fr = frames(src)
            if not picture_ok(fr):
                print("  брак картинки:", c["id"], flush=True)
                continue
            wav = work / f"{c['id']}.wav"
            sh(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-ac", "1", "-ar", "16000", str(wav)])
            ws = editor.transcribe(wav, "small", pl["lang"])
            txt, mark = [], -9
            for w in ws:
                if w["s"] - mark >= 5:
                    mark = w["s"]
                    txt.append(f"({int(mark)}с)")
                txt.append(w["w"])
            c.update(src=src, text=" ".join(txt), real=dur_of(src))
            good.append(c)
            shots += fr
            tot += c["dur"]
        except Exception as e:
            print("  пропуск", c["id"], str(e)[:120], flush=True)
    if sum(c["dur"] for c in good) < MIN_MIN * 60:
        raise RuntimeError(f"после отсева осталось мало: {len(good)} клипов")
    p = edit_plan(nm.get(hero, hero), pl["game"], pl["lang"], good)
    by = {c["id"]: c for c in good}
    segs, chapters, t = [], [], 0.0
    te = by.get(str((p.get("teaser") or {}).get("id"))) or by[str(p["order"][-1]["id"])]
    a = max(0.0, min(float(p.get("teaser", {}).get("start") or 0), te["real"] - 5))
    b = min(te["real"], a + max(5.0, min(8.0, float(p.get("teaser", {}).get("end") or a + 7) - a)))
    base = "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30"
    cold = work / "s000.mp4"
    sh(["ffmpeg", "-y", "-v", "error", "-ss", f"{a:.2f}", "-t", f"{b - a:.2f}", "-i", str(te["src"]), "-vf", f"{base},eq=saturation=1.12:contrast=1.05",
        "-af", f"loudnorm=I=-14:TP=-1.5:LRA=11,afade=t=out:st={b - a - 0.25:.2f}:d=0.25", *ENC, str(cold)])
    segs.append(cold)
    t += dur_of(cold)
    chapters.append((0.0, "Начало" if pl["lang"] == "ru" else "Intro"))
    for i, o in enumerate(p["order"], 1):
        c = by[str(o["id"])]
        if t + c["real"] > MAX_MIN * 60 and i < len(p["order"]):
            continue                                     # последний (сильнейший) клип остаётся всегда
        plate(work / f"p{i}.png", o.get("caption") or nm.get(hero, hero))
        out = work / f"s{i:03d}.mp4"
        e = c["real"]
        sh(["ffmpeg", "-y", "-v", "error", "-i", str(c["src"]), "-loop", "1", "-t", "5", "-i", str(work / f"p{i}.png"), "-filter_complex",
            f"[0:v]{base},fade=t=in:st=0:d=0.2[b];[1:v]format=rgba,fade=t=out:st=4.2:d=0.5:alpha=1[p];[b][p]overlay=0:0:eof_action=pass[v];"
            f"[0:a]loudnorm=I=-14:TP=-1.5:LRA=11,afade=t=in:d=0.15,afade=t=out:st={max(0.1, e - 0.25):.2f}:d=0.25[a]",
            "-map", "[v]", "-map", "[a]", *ENC, str(out)])
        chapters.append((t, o.get("caption") or f"#{i}"))
        segs.append(out)
        t += dur_of(out)
    (work / "list.txt").write_text("".join(f"file '{x.name}'\n" for x in segs), encoding="utf-8")
    final = run / "final.mp4"
    sh(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(work / "list.txt"), "-c", "copy", "-movflags", "+faststart", str(final)])
    has_face = thumbnail(run / "thumb.jpg", shots, face_det(), [str(x) for x in p["thumb"]])
    sh(["ffmpeg", "-y", "-v", "error", "-i", str(final), "-vf", f"fps=1/{max(5, int(t / 24))},scale=320:-1,tile=6x4", "-frames:v", "1", str(run / "sheet.png")])
    fmt = lambda s: f"{int(s // 60)}:{int(s % 60):02d}"
    ru = pl["lang"] == "ru"
    tag = "#dota2 #дота2" if key == "dota" else "#gta6"
    desc = "\n".join([p.get("desc", ""), "", *[f"{fmt(s)} {n}" for s, n in chapters], "",
                      ("Стрим: " if ru else "Stream: ") + f"{nm.get(hero, hero)} — twitch.tv/{hero}", "", f"{tag} #{re.sub(r'[^0-9a-z]', '', hero)}"])
    meta = {"key": key, "hero": hero, "title": str(p["title"])[:95], "desc": desc, "file": str(final), "thumb": str(run / "thumb.jpg"),
            "tags": [nm.get(hero, hero).lower(), hero, "dota 2" if key == "dota" else "gta 6", "twitch", "стримеры" if ru else "streamer"],
            "minutes": round(t / 60, 1), "clips": len(segs) - 1, "face": has_face, "ids": [str(o["id"]) for o in p["order"]]}
    (run / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    db.set_setting(con, f"story_used_{key}", json.dumps(sorted(used | set(meta["ids"]))[-600:]))
    db.set_setting(con, f"story_hero_{key}", hero)
    shutil.rmtree(work, ignore_errors=True)               # исходники этого ролика больше не нужны (диск уже кончался 02.12)
    print("ГОТОВО", json.dumps({k: meta[k] for k in ("key", "hero", "title", "minutes", "clips", "face")}, ensure_ascii=False), str(run), flush=True)
    return meta


def upload(meta):
    from zoneinfo import ZoneInfo
    from googleapiclient.http import MediaFileUpload
    from clipper.promo import add as promo
    from clipper.youtube_agent import api, lang_ok
    pl, con, tz = PLAN[meta["key"]], db.init(), ZoneInfo("Europe/Berlin")
    if not lang_ok(pl["lang"], meta["title"]):
        raise RuntimeError("название не на языке канала")
    last = float(db.setting(con, f"longform_last_{pl['slot']}") or 0)
    now = datetime.now(tz)
    at = now.replace(hour=pl["at"][0], minute=pl["at"][1], second=0, microsecond=0)
    while at < now + timedelta(minutes=50) or at.timestamp() < last + 20 * 3600:
        at += timedelta(days=1)
    yt = api(pl["slot"])
    body = {"snippet": {"title": meta["title"], "description": promo(con, pl["slot"], meta["desc"], pl["lang"])[:4900], "tags": meta["tags"],
                        "categoryId": "20", "defaultLanguage": pl["lang"], "defaultAudioLanguage": pl["lang"]},
            "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False,
                       "publishAt": at.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")}}
    req = yt.videos().insert(part="snippet,status", body=body, media_body=MediaFileUpload(meta["file"], chunksize=8 * 1024 * 1024, resumable=True))
    resp = None
    while resp is None:
        _, resp = req.next_chunk(num_retries=6)
    cover = True
    try:
        yt.thumbnails().set(videoId=resp["id"], media_body=MediaFileUpload(meta["thumb"], mimetype="image/jpeg")).execute()
    except Exception as e:
        cover = False
        print("обложка не поставилась (канал без подтверждённого телефона):", str(e)[:90])
    db.set_setting(con, f"longform_last_{pl['slot']}", str(at.timestamp()))
    db.log(con, "published", f"Лонг-история «{meta['title'][:60]}» ({meta['minutes']} мин) → {pl['slot']}, {at:%d.%m %H:%M}"
                             f"{'' if cover else ' · без своей обложки'}", "longform")
    print("ЗАГРУЖЕН", resp["id"], f"{at:%d.%m %H:%M}", "обложка", cover, flush=True)
    return resp["id"]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("key", choices=list(PLAN))
    ap.add_argument("--upload", action="store_true")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    m = build(a.key, a.force)
    if a.upload:
        upload(m)
