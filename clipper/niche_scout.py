"""Разведчик ниш: раз в день ищет «аутлайеров» — маленькие/новые каналы с огромными просмотрами в наших нишах.
Это готовые к копированию форматы: если у канала 2K подписчиков, а ролик набрал 2 млн — формат работает сам, без базы.
Квота YouTube API: 16 поисков ≈ 1600 единиц в день (загрузка ролика стоит 1600 — бережём).

    python -m clipper.niche_scout
"""
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db  # noqa: E402

Q = [("GTA 6", "en", "GTA 6 EN"), ("ГТА 6", "ru", "GTA 6 RU"), ("GTA 6 secret", "en", "GTA секреты"),
     ("Dota 2", "en", "Dota EN"), ("дота 2", "ru", "Dota RU"), ("AI news", "en", "ИИ-новости (OBSCURA)"),
     ("artificial intelligence scary", "en", "ИИ-страшилки (OBSCURA)"), ("twitch стример", "ru", "РУ-стримеры"),
     ("tech documentary", "en", "Тех-документалки"), ("cyber attack explained", "en", "Кибервойны"),
     ("psychology facts", "en", "Психология"), ("unsolved mystery", "en", "Тайны"), ("history documentary", "en", "История"),
     ("science explained", "en", "Наука"), ("gaming lore", "en", "Игровой лор"), ("документальный фильм", "ru", "РУ-документалки")]


def dur(s):
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", s or "")
    h, mi, se = (int(x or 0) for x in m.groups()) if m else (0, 0, 0)
    return h * 3600 + mi * 60 + se


def run():
    from clipper.youtube_agent import api
    y = api("obscura")
    since = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    found = {}
    for q, lang, niche in Q:
        r = y.search().list(part="snippet", q=q, type="video", order="viewCount", publishedAfter=since,
                            relevanceLanguage=lang, maxResults=25).execute()
        for it in r["items"]:
            found[it["id"]["videoId"]] = niche
    vids = {}
    ids = list(found)
    for i in range(0, len(ids), 50):
        for v in y.videos().list(part="snippet,statistics,contentDetails", id=",".join(ids[i:i + 50])).execute()["items"]:
            vids[v["id"]] = v
    cids = list({v["snippet"]["channelId"] for v in vids.values()})
    chans = {}
    for i in range(0, len(cids), 50):
        for c in y.channels().list(part="snippet,statistics", id=",".join(cids[i:i + 50])).execute()["items"]:
            chans[c["id"]] = c
    out = []
    for vid, v in vids.items():
        c = chans.get(v["snippet"]["channelId"])
        if not c:
            continue
        views = int(v["statistics"].get("viewCount", 0))
        subs = int(c["statistics"].get("subscriberCount", 0) or 0)
        if views < 50_000:
            continue
        score = views / max(subs, 500)                     # во сколько раз ролик перерос базу канала
        out.append({"niche": found[vid], "title": v["snippet"]["title"][:90], "url": f"https://youtu.be/{vid}",
                    "channel": c["snippet"]["title"][:40], "subs": subs, "views": views, "sec": dur(v["contentDetails"]["duration"]),
                    "created": c["snippet"]["publishedAt"][:10], "score": round(score, 1)})
    out.sort(key=lambda x: -x["score"])
    con = db.init()
    db.set_setting(con, "outliers", json.dumps(out[:60], ensure_ascii=False))
    lines = [f"# Разведка ниш — {datetime.now():%d.%m %H:%M}", "", "Маленькие каналы, чьи ролики переросли базу в десятки раз — копируем формат:", ""]
    lines += [f"- ×{o['score']} · {o['niche']} · {o['views']:,} просм. при {o['subs']:,} подп. · {o['sec']} с · «{o['title']}» — {o['channel']} {o['url']}"
              for o in out[:30]]
    (ROOT / "docs" / "OUTLIERS.md").write_text("\n".join(lines), encoding="utf-8")
    db.log(con, "report", f"Разведчик ниш: {len(out)} вирусных роликов, лучший ×{out[0]['score'] if out else 0}", "market-analyst")
    return out


if __name__ == "__main__":
    for o in run()[:15]:
        print(f"x{o['score']:>7} | {o['niche']:18} | {o['views']:>9} views | {o['subs']:>8} subs | {o['sec']:>4}s | {o['title'][:60]}")
