"""«Moment Map»: одна горячая тема — реакции 3–5 разных стримеров в одном Shorts (наш оригинальный монтаж).
Вызывает Охотник за вниманием для каждой горячей темы (раз в 12 ч на тему); можно вручную:
    python -m clipper.moment_map lucia [en|ru]
"""
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db  # noqa: E402

FF = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]

# Настоящие сущности GTA 6 — их можно делать темой и без новостей.
ENTITIES = {"lucia", "jason", "vice city", "leonida", "port gellhorn", "grassrivers", "ambrosia", "kelly", "keys",
            "люсия", "джейсон", "вайс сити", "леонида", "trailer", "трейлер", "update", "обновление", "police", "полиция",
            "heist", "ограбление", "online", "онлайн", "map", "карта", "car", "машина", "boss", "босс"}
_NEWS_CACHE = {"ts": 0, "text": ""}
# Обычные английские слова: в заголовках новостей они есть всегда, но темой не являются.
COMMON_EN = set("""should could would might must shall will find found finds before after again against always another
around because become been being between both cannot come comes coming does doing done down during each every
first from give given gives going gone great have here however into just keep know known last least less little
long look looks made make makes many maybe mean means more most much never next once only other over part
really same says seem seems show shows since some something still such take takes than that their them then
there these thing things think this those though through today together under until upon used using very want
wants week what when where which while whole whose will with within without year years your about above across
also although among anyone anything back best better big came could didnt doesnt dont ever fans finally full
gets good hard high huge just kill spare child play playing players report reportedly rumor rumors leak leaks
latest official officially reveal revealed reveals release released releases date dates news says said""".split())


def _news_text():
    """Заголовки новостей за сутки (GTA 6 / Rockstar), кэш 30 мин. Нет сети — пустая строка."""
    if time.time() - _NEWS_CACHE["ts"] < 1800:
        return _NEWS_CACHE["text"]
    try:
        from clipper.attention_hunter import news_items
        _NEWS_CACHE["text"] = " ".join(i["title"] for i in news_items()).lower()
    except Exception:
        _NEWS_CACHE["text"] = ""
    _NEWS_CACHE["ts"] = time.time()
    return _NEWS_CACHE["text"]


def is_real_topic(kw):
    """30.11: раньше темой становилось любое слово у 3 стримеров («сейчас», «такой», «should», «всплеск»),
    и выходили ролики «4 стримера про блять в GTA 6». Тема проходит, только если это сущность GTA
    или она есть в сегодняшних новостях как отдельное слово."""
    if kw in ENTITIES or any(e in kw.split() or e == kw for e in ENTITIES):
        return True
    if all(w in COMMON_EN for w in kw.split()):
        return False
    news = _news_text()
    return bool(news) and re.search(r"(?<![a-zа-яё])" + re.escape(kw) + r"(?![a-zа-яё])", news) is not None


def build(con, kw, lang="en", hours=24, max_n=5):
    kw = kw.lower().strip()
    if len(kw.replace(" ", "")) < 4 or "'" in kw or "’" in kw or not re.fullmatch(r"[a-zа-яё ]+", kw):
        return None                                    # мусор вроде «they're» — не тема
    if kw in {"клипа", "клип", "клипы", "просмотров", "стрим", "стримеров", "чат", "chat", "stream", "clip", "views"}:
        return None
    if not is_real_topic(kw):
        return None                                    # служебное/обычное слово, а не тема
    sid = f"mmap:{lang}:{re.sub(r'[^a-zа-я0-9]+', '_', kw)}:{time.strftime('%Y%m%d')}"
    if con.execute("SELECT 1 FROM clips WHERE source_id=?", (sid,)).fetchone():
        return None
    rows = [dict(r) for r in con.execute(
        "SELECT * FROM clips WHERE lang=? AND status IN ('approved','published') AND created_at>? AND file_path IS NOT NULL "
        "AND (source_id IS NULL OR (source_id NOT LIKE 'compile:%' AND source_id NOT LIKE 'mmap:%')) "
        "ORDER BY COALESCE(emotion,0) DESC, score DESC", (lang, time.time() - hours * 3600))]
    picked, seen = [], set()
    for c in rows:
        text = f"{c['transcript'] or ''} {c['top_msgs'] or ''} {c['title'] or ''}".lower()
        if kw in text and c["streamer"] not in seen and (ROOT / c["file_path"]).exists():
            picked.append(c)
            seen.add(c["streamer"])
            if len(picked) == max_n:
                break
    if len(picked) < 3:
        return None
    from PIL import Image, ImageDraw
    from factory.graphics import F_HEAD, PINK, W, H, font
    out = ROOT / "media" / "clips" / sid.replace(":", "_")
    out.mkdir(parents=True, exist_ok=True)
    topic = kw.upper()
    head = f"{len(picked)} STREAMERS REACT: {topic}" if lang == "en" else f"{len(picked)} СТРИМЕРА ПРО: {topic}"
    parts = []
    for i, c in enumerate(picked, 1):
        ov = out / f"ov{i}.png"
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([40, 60, W - 40, 200], 30, fill=PINK + (235,))
        d.text((W // 2, 130), f"{c['streamer'].upper()} · {topic}", font=font(F_HEAD, 58), fill=(255, 255, 255),
               anchor="mm", stroke_width=4, stroke_fill=(0, 0, 0))
        img.save(ov)
        seg = out / f"seg{i}.mp4"
        subprocess.run(FF + ["-ss", "0", "-t", "10", "-i", str(ROOT / c["file_path"]), "-i", str(ov), "-filter_complex",
                             "[0:v]scale=1080:1920,fps=30,setsar=1[b];[b][1:v]overlay=0:0[v];[0:a]aresample=48000,"
                             "afade=t=in:d=0.15,afade=t=out:st=9.7:d=0.3[a]", "-map", "[v]", "-map", "[a]",
                             "-c:v", "h264_nvenc", "-cq", "20", "-c:a", "aac", "-b:a", "192k", str(seg)], check=True)
        parts.append(seg)
    card = out / "card.png"
    img = Image.new("RGBA", (W, H), (0, 0, 0, 170))
    d = ImageDraw.Draw(img)
    y = H // 2 - 160
    for line in re.findall(r".{1,16}(?:\s|$)", head):
        d.text((W // 2, y), line.strip(), font=font(F_HEAD, 92), fill=(255, 255, 255), anchor="mm", stroke_width=5,
               stroke_fill=(0, 0, 0))
        y += 110
    img.save(card)
    intro = out / "intro.mp4"
    subprocess.run(FF + ["-i", str(parts[0]), "-i", str(card), "-filter_complex",
                         "[0:v]trim=0:1.3,setpts=PTS-STARTPTS[b];[b][1:v]overlay=0:0[v];[0:a]atrim=0:1.3,asetpts=PTS-STARTPTS[a]",
                         "-map", "[v]", "-map", "[a]", "-c:v", "h264_nvenc", "-cq", "20", "-c:a", "aac", "-b:a", "192k",
                         str(intro)], check=True)
    lst = out / "list.txt"
    lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in [intro] + parts), encoding="utf-8")
    final = out / "clip.mp4"
    subprocess.run(FF + ["-f", "concat", "-safe", "0", "-i", str(lst), "-c:v", "h264_nvenc", "-cq", "19", "-c:a", "aac",
                         "-b:a", "192k", "-movflags", "+faststart", str(final)], check=True)
    cover = out / "cover.jpg"
    subprocess.run(FF + ["-ss", "0.6", "-i", str(final), "-frames:v", "1", str(cover)])
    for p in parts + [intro]:
        p.unlink(missing_ok=True)
    names = ", ".join(c["streamer"] for c in picked)
    rel = lambda p: str(p.relative_to(ROOT)).replace("\\", "/")
    dur = 1.3 + 10 * len(picked)
    cid = db.insert(con, "clips", channel="compilation", streamer="Moment Map", category="Grand Theft Auto VI", lang=lang,
                    stream_title=head, burst_ts=time.time(), clip_start=0, clip_end=dur, score=9.9, n_msgs=0, n_users=99,
                    top_msgs=[f"moment map «{kw}»: {names}"], title=head, status="approved", file_path=rel(final),
                    cover_path=rel(cover), duration=dur, emotion=9.0, source_id=sid,
                    transcript=f"{head}: {names}")
    credit = "\n".join(f"{c['streamer']} — twitch.tv/{c['channel']}" for c in picked)
    if lang == "en":
        copy = {"title": f"{len(picked)} streamers react to {kw.title()} in GTA 6 😳 #shorts",
                "desc": f"Everyone is talking about {kw.title()} — here's how {names} reacted.\n\nCredits:\n{credit}",
                "tags": ["gta6", kw.replace(" ", ""), "streamers", "gta6news", "twitchclips"],
                "comment": "whose reaction was the best? 👇"}
    else:
        copy = {"title": f"{len(picked)} стримера про {kw} в GTA 6 😳", "desc": f"Все обсуждают {kw} — реакции: {names}\n\n{credit}",
                "tags": ["gta6", kw.replace(" ", ""), "стримеры"], "comment": "чья реакция лучше? 👇"}
    for plat in ("shorts", "tiktok"):
        db.set_setting(con, f"copy_{cid}_{plat}", json.dumps(copy, ensure_ascii=False))
    pins = json.loads(db.setting(con, "curator_pins") or "{}")
    for place in (f"{lang}_shorts", f"{lang}_tiktok"):
        pins[place] = [cid] + [i for i in pins.get(place, []) if i != cid]
    db.set_setting(con, "curator_pins", json.dumps(pins))
    db.log(con, "clip_ready", f"Moment Map «{kw}» (#{cid}): {names} → первым в очереди {lang.upper()} Shorts и TikTok",
           "attention-hunter")
    return cid


if __name__ == "__main__":
    k = sys.argv[1] if len(sys.argv) > 1 else "lucia"
    print(build(db.init(), k, sys.argv[2] if len(sys.argv) > 2 else "en"))
