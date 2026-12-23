"""«Охотник за вниманием»: радар событий GTA, которые сейчас крадут внимание интернета.
Каждые 10 мин: Reddit (r/GTA6, r/GTA rising/new — скорость апвоутов), Google News (GTA 6, Rockstar), Rockstar Newswire.
Находит ВСПЛЕСК (тема у многих источников / пост набирает быстро) → setting hot_topics (ключевые слова, вес, время).
Куратор поднимает клипы, где стример говорит/реагирует на горячую тему (+до 7), заголовки получают её слова.
Новая горячая тема → 🚨 в Telegram: что взрывается, где, что фабрика уже сделала.
    python -m clipper.attention_hunter [--once]
"""
import html
import json
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db  # noqa: E402

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) gta-radar/1.0"}
REDDIT = []          # Reddit блокирует ботов без ключа — не обходим; главный сигнал — наши же стримы (stream_items)
NEWS = ["https://news.google.com/rss/search?q=%22GTA+6%22+when:1d&hl=en-US&gl=US&ceid=US:en",
        "https://news.google.com/rss/search?q=Rockstar+Games+when:1d&hl=en-US&gl=US&ceid=US:en",
        "https://news.google.com/rss/search?q=GTA+6+when:1d&hl=ru&gl=RU&ceid=RU:ru"]
STOP = set("""the a an and or of to in on for with is are was were be this that it its gta gta6 gta vi 6 rockstar games
game new how what why when you your my i we they he she just about from at by as not has have can will all more
out up no so if me our one get got like after now first video says said vs reddit here there this that what who
really yeah okay bro chat lol lmao omg wait come going gonna know think look right yes oh hey dont thats
well even still back much good make take want need time people thing things way best better actually play playing gonna wanna then them their there's over into only also very some it's that's shit crazy fuck fucking damn bruh dude guys stream streamer просмотров клипа клип клипы views clip
это что как так вот там тут уже нет да ну все всё чат его она они мне меня тебя""".split())


def _get(url, timeout=12):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def reddit_items():
    out = []
    for u in REDDIT:
        try:
            data = json.loads(_get(u))
        except Exception:
            continue
        for ch in data.get("data", {}).get("children", []):
            d = ch["data"]
            age_h = max(0.25, (time.time() - d.get("created_utc", time.time())) / 3600)
            vel = (d.get("score", 0) + 2 * d.get("num_comments", 0)) / age_h        # attention per hour
            if "LivestreamFail" in u and not re.search(r"gta|grand theft|rockstar|vice city|lucia|jason", d.get("title", ""), re.I):
                continue
            out.append({"src": "reddit", "title": d.get("title", ""), "url": "https://reddit.com" + d.get("permalink", ""),
                        "vel": round(vel), "age_h": round(age_h, 1)})
    return out


def news_items():
    out = []
    for u in NEWS:
        try:
            root = ET.fromstring(_get(u))
        except Exception:
            continue
        for it in root.iter("item"):
            out.append({"src": "news", "title": (it.findtext("title") or "").rsplit(" - ", 1)[0],
                        "url": it.findtext("link") or "", "vel": 50, "age_h": 0})
    return out[:60]


def stream_items(con):
    """что взрывается у НАШИХ стримеров: слова из речи/чата клипов за 2 ч, сразу у ≥3 разных стримеров"""
    rows = con.execute("SELECT streamer, transcript, top_msgs FROM clips WHERE created_at > ?", (time.time() - 7200,)).fetchall()
    by = {}
    for st, tr, tm in rows:
        for k in keywords(f"{tr or ''} {tm or ''}"):
            if " " not in k:
                by.setdefault(k, set()).add(st)
    return [{"src": "stream", "title": f"{k} — у {len(v)} стримеров: {', '.join(sorted(v)[:5])}", "url": "", "vel": 400 * len(v),
             "age_h": 0, "kw": k} for k, v in by.items() if len(v) >= 3]


def keywords(title):
    words = re.findall(r"[A-Za-zА-Яа-яЁё][\w'\-]{3,}", title)
    toks = [w.lower() for w in words if w.lower() not in STOP and "'" not in w and "’" not in w]
    bi = [f"{a} {b}" for a, b in zip(toks, toks[1:])]
    return set(toks) | set(bi)


def scan(con):
    items = reddit_items() + news_items() + stream_items(con)
    if not items:
        return [], items
    weight = Counter()
    nitems = Counter()
    where = {}
    for it in items:
        for k in ({it["kw"]} if "kw" in it else keywords(it["title"])):
            weight[k] += 1 + min(it["vel"], 3000) / 300                   # many sources + fast growth
            where.setdefault(k, it)
            nitems[k] += 1
    srcs = Counter()
    for it in items:
        for k in ({it["kw"]} if "kw" in it else keywords(it["title"])):
            srcs[(k, it["src"])] += 1
    hot = []
    for k, w in weight.most_common(40):
        both = sum(1 for src in ("reddit", "news", "stream") if srcs[(k, src)] > 0) >= 2
        if nitems[k] < 2 and not k in {i.get("kw") for i in items}:
            continue                                   # одна статья — не тренд (было: «they're»)
        if w >= 6 or (both and w >= 4):
            hot.append({"kw": k, "w": round(w, 1), "both": both, "ex": where[k]["title"][:120], "url": where[k]["url"], "ts": time.time()})
    # drop sub-words of a hot bigram (keep "trailer 3", not also "trailer")
    big = {h["kw"] for h in hot if " " in h["kw"]}
    hot = [h for h in hot if " " in h["kw"] or not any(h["kw"] in b.split() for b in big)][:12]
    return hot, items


def run(con, notify=True):
    hot, items = scan(con)
    prev = {h["kw"]: h for h in json.loads(db.setting(con, "hot_topics") or "[]") if time.time() - h["ts"] < 12 * 3600}
    fresh = [h for h in hot if h["kw"] not in prev]
    for h in hot:
        prev[h["kw"]] = h
    db.set_setting(con, "hot_topics", json.dumps(sorted(prev.values(), key=lambda h: -h["w"])[:20], ensure_ascii=False))
    for h in hot[:3]:                                  # Moment Map: реакции стримеров на горячую тему — сразу в очередь
        for lang in ("en", "ru"):
            try:
                from clipper.moment_map import build
                build(con, h["kw"], lang)
            except Exception as e:
                db.log(con, "error", f"Moment Map «{h['kw']}»: {str(e)[:100]}", "attention-hunter")
    top_posts = sorted([i for i in items if i["src"] == "reddit"], key=lambda i: -i["vel"])[:5]
    lines = [f"# Радар внимания — {time.strftime('%d.%m %H:%M')}", "", "## Горячие темы"] + \
            [f"- **{h['kw']}** (вес {h['w']}{', стримы+новости' if h['both'] else ''}) — {h['ex']}" for h in hot] + \
            ["", "## Быстрее всего растёт на Reddit"] + [f"- {p['vel']}/ч · {p['title'][:100]} {p['url']}" for p in top_posts]
    (ROOT / "docs" / "ATTENTION.md").write_text("\n".join(lines), encoding="utf-8")
    db.log(con, "report", f"Охотник за вниманием: {len(items)} сигналов, горячих тем {len(hot)}, новых {len(fresh)}", "attention-hunter")
    big = [h for h in fresh if h["both"] or h["w"] >= 10]
    if notify and big:
        try:
            from clipper import boss
            msg = "🚨 <b>Взрывается вокруг GTA прямо сейчас</b>\n\n" + "\n\n".join(
                f"🔥 <b>{html.escape(h['kw'])}</b> — {html.escape(h['ex'])}\n{h['url']}" for h in big[:3]) + \
                "\n\n✅ Фабрика уже: клипы, где стримеры реагируют на это, идут первыми в очереди; слова темы — в заголовки."
            boss.note(con, msg)
        except Exception as e:
            db.log(con, "error", f"Охотник: Telegram {str(e)[:100]}", "attention-hunter")
    return lines


def hot_boost(con, c):
    """для куратора: + до 7 баллов, если клип про горячую тему (стример говорит/чат пишет её слова)"""
    try:
        hot = json.loads(db.setting(con, "hot_topics") or "[]")
    except Exception:
        return 0.0
    text = " ".join([(c.get("transcript") or ""), (c.get("title") or ""), (c.get("top_msgs") or "")]).lower()
    s = 0.0
    for h in hot:
        if h["kw"] in text and time.time() - h["ts"] < 12 * 3600:
            s += 3.0 if " " in h["kw"] else 1.5
    return min(7.0, s)


def main():
    con = db.init()
    if "--once" in sys.argv:
        print("\n".join(run(con, notify="--tg" in sys.argv)))
        return
    while True:
        try:
            run(con)
        except Exception as e:
            db.log(con, "error", f"Охотник за вниманием: {str(e)[:160]}", "attention-hunter")
        time.sleep(600)


if __name__ == "__main__":
    main()
