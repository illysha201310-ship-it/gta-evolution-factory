"""Archivist agent: the funniest moments of streams that already ENDED.

Twitch viewers clip the best moments themselves; the most-viewed community clips of the last 24h are the
proven funniest. Every 30 min we take the top ones per streamer, re-edit them in our format
(cam on top, subtitles, B&W reaction cut, RU sponsor ads) and run them through QC like live clips.

    python -m clipper.vod            (loop; started by the supervisor)
    python -m clipper.vod --once
"""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db  # noqa: E402
from clipper import editor, publish  # noqa: E402

NOWIN = 0x08000000 if sys.platform == "win32" else 0
OUT = ROOT / "media" / "clips"
DL = ROOT / "media" / "vod_dl"


def top_clips(login, n=8, rng="24hr"):
    r = subprocess.run([sys.executable, "-m", "yt_dlp", "--no-warnings", "--flat-playlist", "--playlist-end", str(n),
                        "--print", "%(id)s\t%(view_count)s\t%(duration)s\t%(webpage_url)s\t%(title)s",
                        f"https://www.twitch.tv/{login}/clips?filter=clips&range={rng}"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90, creationflags=NOWIN)
    out = []
    for ln in r.stdout.splitlines():
        p = ln.split("\t")
        if len(p) == 5 and p[1].isdigit():
            out.append({"id": p[0], "views": int(p[1]), "dur": float(p[2] or 0), "url": p[3], "title": p[4].strip()})
    return out



def clip_game(url):
    """категории клипа Twitch (например ['Dota 2'] или ['Just Chatting'])"""
    try:
        r = subprocess.run([sys.executable, "-m", "yt_dlp", "-j", "--no-warnings", url], capture_output=True, text=True,
                           timeout=60, creationflags=NOWIN)
        return json.loads(r.stdout).get("categories") or []
    except Exception:
        return []


def plays_gta(con, login):
    """Is the streamer on GTA now / in the latest broadcast? (community clips of the last 24 h are then GTA)"""
    import json as _j, re as _re, time as _t
    st = _j.loads(db.setting(con, "clipper_state") or "{}")
    for c in st.get("channels", []):
        if c["login"] == login and c.get("live"):
            return "Grand Theft Auto" in (c.get("category") or "")
    key = f"plays_gta_{login}"
    cached = db.setting(con, key)
    if cached and _t.time() - float(cached.split("|")[0]) < 6 * 3600:
        return cached.endswith("|1")
    r = subprocess.run([sys.executable, "-m", "yt_dlp", "--no-warnings", "--flat-playlist", "-I", "1:1", "--print", "%(title)s",
                        f"https://www.twitch.tv/{login}/videos?filter=archives&sort=time"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90, creationflags=NOWIN)
    ok = bool(_re.search(r"GTA|ГТА|Grand Theft Auto|Vice City|Вайс", r.stdout, _re.I))
    db.set_setting(con, key, f"{_t.time()}|{int(ok)}")
    return ok


def run_once(con, conf, wide=()):
    """wide: языки, где каналы пустеют. Для них берём топ-клипы за месяц и с порогом просмотров втрое ниже"""
    vc = conf.get("vod", {})
    done = 0
    for ch in conf["channels"]:
        lang = ch.get("lang", "ru")
        min_views = vc.get("min_views", {}).get(lang, 1000) // (3 if publish.campaign_for(conf, ch["login"]) else 1)
        if ch.get("game"):
            min_views = vc.get("min_views_game", 800)      # Dota-стримеры: клипы набирают меньше, чем GTA-хайп
        if conf.get("only_gta") and not ch.get("game") and lang not in vc.get("any_category_langs", []) \
                and not plays_gta(con, ch["login"]):          # общие каналы (Chat Went Crazy) берут топ-клипы любой категории
            continue
        try:
            clips = top_clips(ch["login"], 30, "30d") if lang in wide else top_clips(ch["login"])
        except Exception:
            continue
        picked = 0
        for c in clips:
            if picked >= (vc.get("campaign_per_channel", 6) if publish.campaign_for(conf, ch["login"]) else vc.get("per_channel", 2)):
                break
            if c["views"] < (min_views / 3 if lang in wide else min_views) or c["dur"] < vc.get("min_sec", 8):
                continue
            if con.execute("SELECT 1 FROM clips WHERE source_id=?", (f"tw:{c['id']}",)).fetchone():
                continue
            games = clip_game(c["url"])                    # настоящая игра клипа; раньше всем писалось «GTA 6»
            if any(x in g for g in games for x in ("Movie Night", "Watch Part", "Slots", "Casino", "Virtual Casino")):
                continue                                   # чужое кино = страйк, казино = запрет владельца
            if ch.get("game") and ch["game"] not in games:
                continue                                   # Dota-канал: только геймплей Dota, не «Just Chatting»
            picked += 1
            camp = publish.campaign_for(conf, ch["login"])
            tid = db.insert(con, "tasks", title=f"Архив: {ch['name']} — {c['title'][:60]}", kind="clip", agent_id="archivist",
                            status="running", started_at=db.now(), created_by="archivist", depends_on=[],
                            input=f"{c['url']} · {c['views']} просмотров")
            con.execute("UPDATE agents SET status='Editing', current_task_id=? WHERE id='archivist'", (tid,))
            con.commit()
            title = f"{ch['name']}: «{c['title']}»" if lang == "ru" else f"{ch['name']}: “{c['title']}”"
            cid = db.insert(con, "clips", channel=ch["login"], streamer=ch["name"], category=ch.get("game") or ", ".join(games), lang=lang,
                            stream_title=c["title"], burst_ts=db.now(), clip_start=0, clip_end=c["dur"], score=0,
                            n_msgs=c["views"], n_users=c["views"], top_msgs=[f"{c['views']} просмотров клипа"], title=title,
                            status="rendering", task_id=tid, source_id=f"tw:{c['id']}")
            try:
                DL.mkdir(parents=True, exist_ok=True)
                src = DL / f"{c['id']}.mp4"
                subprocess.run([sys.executable, "-m", "yt_dlp", "--no-warnings", "-f", "best[height<=720]/best", "-o", str(src),
                                c["url"]], capture_output=True, timeout=300, creationflags=NOWIN)
                if not src.exists():
                    raise RuntimeError("клип не скачался")
                r = editor.make_clip([src], 0, c["dur"], OUT / f"{cid:05d}_{ch['login']}", title, f"twitch.tv/{ch['login']}",
                                     "", conf.get("whisper_model", "small"), burst_off=c["dur"] * 0.6, lang=lang,
                                     banner=None if camp else (conf.get("banner") or {}).get(lang),
                                     ads=None if (camp or ch.get("game")) else (conf.get("ads") or {}).get(lang))   # Dota: без рекламы, пока владелец не найдёт спонсора
                src.unlink(missing_ok=True)
                rel = lambda p: str(Path(p).relative_to(ROOT)).replace("\\", "/")
                db.update(con, "clips", cid, file_path=rel(r["file"]), cover_path=rel(r["cover"]), duration=round(c["dur"], 1),
                          transcript=r["transcript"][:4000], emotion=(r.get("emotion") or {}).get("score"), status="pending")
                db.update(con, "tasks", tid, status="done", finished_at=db.now(), runtime_used="local", output=rel(r["file"]))
                db.log(con, "clip_ready", f"Архивариус: клип #{cid} из прошедшего эфира {ch['name']} "
                                          f"({c['views']} просмотров у зрителей)", "archivist", tid)
                clip = dict(con.execute("SELECT * FROM clips WHERE id=?", (cid,)).fetchone())
                ok, why = publish.quality_gate(clip, r, conf)
                if ok and conf.get("auto_approve"):
                    publish.export(con, cid, actor="clip-qa")
                elif not ok:
                    db.update(con, "clips", cid, status="rejected", error="QC: " + why, decided_at=db.now())
                    db.log(con, "qc_reject", f"Клип #{cid} отбракован: {why}", "clip-qa")
                done += 1
            except Exception as e:
                db.update(con, "clips", cid, status="failed", error=str(e)[:800])
                db.update(con, "tasks", tid, status="failed", finished_at=db.now(), error=str(e)[:800])
            con.execute("UPDATE agents SET status='Waiting', current_task_id=NULL WHERE id='archivist'")
            con.commit()
    return done


def hungry(con):
    """языки каналов, у которых в отложке меньше двух роликов"""
    import json as _j
    return {lg for slot, lg in (("ru2", "ru"), ("en", "ru"), ("us2", "en"), ("us3", "en"))
            if sum(x > time.time() for x in _j.loads(db.setting(con, f"yt_sched_{slot}") or "[]")) < 2}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--wide", default="", help="ru,en: искать за месяц")
    a = ap.parse_args()
    con = db.init()
    if not con.execute("SELECT 1 FROM agents WHERE id='archivist'").fetchone():
        con.execute("INSERT INTO agents(id,name,title,dept,reports_to,runtime,model_tier,implemented,tools,kpis,created_at)"
                    " VALUES('archivist','Архивариус','VOD Archivist','Production','clip-editor','local','fast',1,"
                    "'yt-dlp,ffmpeg,whisper','Лучшие моменты прошедших эфиров',?)", (db.now(),))
        db.log(con, "hire", "Нанят агент: Архивариус — режет лучшие моменты закончившихся эфиров", "archivist")
        con.commit()
    while True:
        conf = publish.cfg()
        if db.setting(con, "kill_switch") == "on" and not a.once:
            time.sleep(60)                             # микс качает клипы: ждём минуту, а не полчаса
            continue
        if True:
            n = run_once(con, conf, set(a.wide.split(",")) if a.wide else hungry(con))
            db.log(con, "archive", f"Архивариус: проход завершён, новых клипов из прошедших эфиров: {n}", "archivist")
        if a.once:
            break
        time.sleep(conf.get("vod", {}).get("every_sec", 1800))


if __name__ == "__main__":
    main()
