"""Удержание: сколько людей остались, а не смахнули, и сколько досмотрели. Только чтение YouTube Analytics API.

    python -m clipper.retention          собрать и показать выводы
Раз в день запускает supervisor. Пишет setting retention = {id: {slot, title, sec, views, stay, pct, subs}}; цифры Google отстают на 2–3 дня.
stay = доля просмотров, где зритель не смахнул ролик сразу (engagedViews / views); pct = средний досмотр, % (больше 100 = пересматривали).
Что видно на 19.12.2026: у роликов от 3000 просмотров stay 55%, pct 83%; у застрявших на 1000–1500 stay 48%, pct 55%.
"""
import json
import re
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db  # noqa: E402
from clipper import youtube_agent as y  # noqa: E402

SLOTS = ("dota1", "ru2", "us3", "us2", "en2", "en", "obscura")
STAY, PCT = 55, 80                                       # планка: столько у роликов, которые вышли за 3000


def seconds(iso):
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    return sum(int(v or 0) * k for v, k in zip(m.groups(), (3600, 60, 1))) if m else 0


def one(slot, vids):
    from googleapiclient.discovery import build
    title, out = {v["id"]: v["title"] for v in vids}, {}
    an, yt, ids = build("youtubeAnalytics", "v2", credentials=y.creds(slot), cache_discovery=False), y.api(slot), list(title)
    for i in range(0, len(ids), 50):
        part = ",".join(ids[i:i + 50])
        sec = {x["id"]: seconds(x["contentDetails"]["duration"]) for x in yt.videos().list(part="contentDetails", id=part).execute()["items"]}
        for r in an.reports().query(ids="channel==MINE", startDate="2026-11-01", endDate=time.strftime("%Y-%m-%d"), dimensions="video",
                                    metrics="views,engagedViews,averageViewPercentage,subscribersGained", filters=f"video=={part}").execute().get("rows", []):
            if r[1] >= 20 and 5 <= sec.get(r[0], 0) <= 70:       # лонги и ролики без показов не сравниваем
                out[r[0]] = {"slot": slot, "title": title[r[0]], "sec": sec[r[0]], "views": r[1], "stay": round(100 * r[2] / r[1]),
                             "pct": round(r[3]), "subs": r[4]}
    return out


def collect(con):
    old, new, bad = json.loads(db.setting(con, "retention") or "{}"), {}, []
    jobs = {s: [v for v in json.loads(db.setting(con, f"yt_stats_{s}") or "[]") if v.get("status") == "public"] for s in SLOTS}
    with ThreadPoolExecutor(4) as ex:
        for s, f in [(s, ex.submit(one, s, v)) for s, v in jobs.items() if v]:
            try:
                new.update(f.result())
            except Exception as e:  # noqa: BLE001
                bad.append(f"{s}: {str(e)[:90]}")
                new.update({k: v for k, v in old.items() if v["slot"] == s and "stay" in v})   # канал не ответил: прошлые цифры
    if bad:
        db.log(con, "warn", "Удержание не собрано: " + "; ".join(bad), "market-analyst")
    if new:
        db.set_setting(con, "retention", json.dumps(new, ensure_ascii=False))
    return new


def med(rows, k):
    return round(statistics.median(v[k] for v in rows)) if rows else 0


def summary(out):
    L = []
    for s in SLOTS:
        r = [v for v in out.values() if v["slot"] == s]
        if r:
            L.append(f"{s:8} роликов {len(r):3} | не смахнули {med(r, 'stay')}% (надо {STAY}) | досмотр {med(r, 'pct')}% (надо {PCT}) | "
                     f"длина {med(r, 'sec')} с | просмотры {med(r, 'views')}")
    hit = [v for v in out.values() if v["stay"] >= STAY and v["pct"] >= PCT]
    L.append(f"обе планки взяли {len(hit)} из {len(out)}, у них просмотров {med(hit, 'views')}")
    return "\n".join(L)


if __name__ == "__main__":
    print(summary(collect(db.init())))
