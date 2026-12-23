"""Обновить названия уже загруженных Shorts по статистике: шаблонное название + слабые просмотры → название по содержанию.
Хиты не трогаем. Старые названия сохраняются в data/titles_backup.json.

    python -m clipper.refresh_titles [slot ...] [--max 8] [--dry]
"""
import argparse
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db  # noqa: E402
from clipper import copywriter  # noqa: E402
from clipper.youtube_agent import api  # noqa: E402

BACKUP = ROOT / "data" / "titles_backup.json"


def run(slot, limit=8, dry=False):
    con = db.init()
    y = api(slot)
    up = {v: int(k) for k, v in json.loads(db.setting(con, f"yt_uploaded_{slot}") or "{}").items() if str(k).isdigit()}
    back = json.loads(BACKUP.read_text(encoding="utf-8")) if BACKUP.exists() else {}
    ids = [v for v in up if v not in back][-100:]
    items = []
    for i in range(0, len(ids), 50):
        items += y.videos().list(part="snippet,statistics,status", id=",".join(ids[i:i + 50])).execute()["items"]
    views = lambda v: int(v["statistics"].get("viewCount", 0))
    pub = [views(v) for v in items if v["status"]["privacyStatus"] == "public"]
    bar = 1.3 * statistics.median(pub) if pub else 0
    todo = [v for v in items if copywriter.TEMPLATE.search(v["snippet"]["title"].replace("#shorts", "").strip())
            and (v["status"]["privacyStatus"] != "public" or views(v) <= bar)]
    todo.sort(key=lambda v: v["snippet"]["publishedAt"], reverse=True)          # свежие и запланированные важнее
    n = 0
    for v in todo[:limit]:
        row = con.execute("SELECT * FROM clips WHERE id=?", (up[v["id"]],)).fetchone()
        if not row or len(row["transcript"] or "") < 60:
            continue
        d = copywriter._llm(dict(row), "shorts", [x["snippet"]["title"] for x in items][:12])
        if not d:
            continue
        s, old = v["snippet"], v["snippet"]["title"]
        new = d["title"] + " #shorts"
        print(f"{slot} {views(v):>6} | {old[:60]} → {new}", flush=True)
        if dry:
            continue
        y.videos().update(part="snippet", body={"id": v["id"], "snippet": {
            "title": new, "categoryId": s["categoryId"], "description": s.get("description", ""), "tags": s.get("tags", []),
            **({"defaultLanguage": s["defaultLanguage"]} if s.get("defaultLanguage") else {})}}).execute()
        back[v["id"]] = {"slot": slot, "old": old, "new": new, "views": views(v), "at": time.time()}
        BACKUP.write_text(json.dumps(back, ensure_ascii=False, indent=1), encoding="utf-8")
        n += 1
    return n


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("slots", nargs="*", default=["dota1", "ru2", "us3", "us2", "en2", "en"])
    ap.add_argument("--max", type=int, default=8)
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    for sl in a.slots:
        try:
            print(sl, "обновлено", run(sl, a.max, a.dry))
        except Exception as e:  # noqa: BLE001
            print(sl, "пропуск:", str(e)[:120])
