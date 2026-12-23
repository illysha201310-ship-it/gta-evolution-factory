"""VOD Hunter: streamers who were OFFLINE while we recorded live get clipped from their past broadcasts.

For every channel with few fresh clips (Buster first) it takes the latest Twitch VODs (falls back to a full stream
uploaded on YouTube by the streamer), downloads only AUDIO of a few 40-min windows, finds the loudest sustained
reactions (screams / laughter) and downloads just those ~35 s of video, then edits them with the normal editor + QC.
    python -m clipper.vod_hunter                 (loop: every 2 h)
    python -m clipper.vod_hunter --once buster   (one pass, only these channels)
"""
import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db  # noqa: E402
from clipper import editor, publish  # noqa: E402
from clipper.run import auto_title  # noqa: E402
from clipper.vod_campaign import hms, peaks, ytdlp  # noqa: E402

WORK = ROOT / "media" / "vod_dl"
WIN = 40 * 60          # audio window length
PER_WIN = 2            # moments per window
MIN_GAP_H = 20         # do not re-hunt a channel more often


GTA = re.compile(r"GTA|ГТА|Grand Theft Auto|Vice City|Вайс", re.I)


def vods(login, n=2):
    """Latest GTA past broadcasts on Twitch -> [(url, id, duration, title, first)], newest first.
    The OLDEST GTA stream in the list is marked first=True: that is where the first reaction to the game is."""
    out = []
    r = ytdlp(["--flat-playlist", "-I", "1:12", "--print", "%(id)s\t%(duration)s\t%(title)s",
               f"https://www.twitch.tv/{login}/videos?filter=archives&sort=time"], timeout=120)
    for line in r.stdout.splitlines():
        p = line.split("\t")
        if len(p) == 3 and p[1] not in ("NA", "None") and float(p[1]) > 1800 and GTA.search(p[2]):
            out.append([f"https://www.twitch.tv/videos/{p[0].lstrip('v')}", p[0], float(p[1]), p[2], False])
    if not out:
        return []
    out[-1][4] = True
    pick = out[:n] + ([out[-1]] if len(out) > n else [])
    return [tuple(x) for x in pick]


def youtube_streams(name, login, n=1):
    r = ytdlp(["--flat-playlist", "--print", "%(id)s\t%(duration)s\t%(channel)s\t%(title)s",
               f"ytsearch8:{name} GTA 6 стрим" if re.search("[а-я]", name, re.I) else f"ytsearch8:{name} GTA 6 full stream"],
              timeout=120)
    out = []
    for line in r.stdout.splitlines():
        p = line.split("\t")
        if len(p) != 4 or p[1] in ("NA", "None") or float(p[1]) < 3600:
            continue
        ch = p[2].lower()
        if login.lower() in ch.replace(" ", "") or name.lower() in ch:   # only the streamer's own channel uploads
            if GTA.search(p[3]):
                out.append((f"https://www.youtube.com/watch?v={p[0]}", "yt" + p[0], float(p[1]), p[3], False))
    return out[:n]


def hunter_gate(r, early=False):
    """No chat in a VOD, so the streamer's own reaction must carry the clip: emotion score + real speech.
    A loud peak alone (music, explosion, shouting at a teammate) is not enough."""
    emo = (r.get("emotion") or {}).get("score")
    if emo is None or emo < (2.0 if early else 3.0):
        return False, f"стример почти не реагирует (эмоции {emo}/10)"
    if (r.get("words") or 0) < 6:
        return False, f"мало речи ({r.get('words')} слов)"
    if (r.get("real") or 0) < 15:
        return False, "слишком короткий"
    return True, "ok"


def windows(dur, first=False):
    """Audio windows spread over the stream. On the first GTA stream the opening is the gold: first launch,
    first look at Vice City -> windows from minute 3."""
    starts = [180, 180 + WIN, dur * 0.5] if first else [1200, dur * 0.45, dur * 0.75]
    return [(int(s), int(min(dur, s + WIN))) for s in starts if s + 300 < dur]


def game_at(url, t, _cache={}):
    """какая игра шла в эту минуту эфира (главы Twitch). Название эфира врёт: «REACTS + GTA 6» это часы болтовни"""
    if url not in _cache:
        try:
            _cache[url] = json.loads(ytdlp(["-J", "--no-warnings", url], timeout=120).stdout).get("chapters") or []
        except Exception:  # noqa: BLE001
            _cache[url] = []
    return next((c.get("title") for c in _cache[url] if c["start_time"] <= t < c["end_time"]), None)


def hunt(con, conf, ch):
    login, name, lang = ch["login"], ch["name"], ch.get("lang", "ru")
    found = vods(login) or youtube_streams(name, login)
    if not found:
        db.log(con, "archivist", f"Охотник: у {name} нет доступных записей эфиров", "archivist")
        return 0
    made = 0
    camp = publish.campaign_for(conf, login)
    for url, vid, dur, vtitle, first in found:
        for w0, w1 in windows(dur, first):
            audio = WORK / f"{login}_{vid}_{w0}.m4a"
            ytdlp(["-f", "bestaudio/audio_only/worst", "--download-sections", f"*{hms(w0)}-{hms(w1)}", "-o", str(audio), url],
                  timeout=1800)
            if not audio.exists():
                continue
            try:
                moments = peaks(audio, PER_WIN, w0)
            finally:
                audio.unlink(missing_ok=True)
            for t, sc in moments:
                sid = f"vodhunt:{login}:{vid}:{int(t)}"
                if sc < 6 or con.execute("SELECT 1 FROM clips WHERE source_id=?", (sid,)).fetchone():
                    continue                                    # quiet peak = not a reaction
                game = game_at(url, t) if "twitch.tv" in url else None
                a0, a1 = max(0, t - 24), min(dur, t + 11)
                src = WORK / f"{login}_{vid}_{int(t)}.mp4"
                ytdlp(["-f", "best[height<=1080][fps<=60]/best", "--download-sections", f"*{hms(a0)}-{hms(a1)}",
                       "-o", str(src), url], timeout=900)
                if not src.exists():
                    continue
                early = first and t < 180 + 2 * WIN and (not game or bool(GTA.search(game)))
                hook = ((f"Первая реакция {name} на GTA 6 😳" if lang == "ru" else f"{name}'s FIRST reaction to GTA 6 😳")
                        if early else auto_title(name, [], lang)[0])
                cid = db.insert(con, "clips", channel=login, streamer=name, category=(game or vtitle)[:80], lang=lang,
                                stream_title=vtitle if not game or GTA.search(game) else "", burst_ts=t, clip_start=a0, clip_end=a1, score=round(sc, 2),
                                n_msgs=0, n_users=0, top_msgs=[f"всплеск звука +{sc:.1f} dB (запись эфира)"], title=hook,
                                status="rendering", source_id=sid)
                qfmt = (lambda ph: f"{name}: «{ph}»" if ph else None) if lang == "ru" else \
                    (lambda ph: f"{name}: “{ph}”" if ph else None)
                try:
                    r = editor.make_clip([src], 0, a1 - a0, ROOT / "media" / "clips" / f"{cid:05d}_{login}", hook,
                                         f"twitch.tv/{login}", vtitle[:60], conf.get("whisper_model", "small"),
                                         burst_off=t - a0, lang=lang, title_fn=None if early else qfmt,
                                         banner=None if camp else (conf.get("banner") or {}).get(lang),
                                         ads=None if camp else (conf.get("ads") or {}).get(lang))
                    rel = lambda p: str(Path(p).relative_to(ROOT)).replace("\\", "/")
                    db.update(con, "clips", cid, file_path=rel(r["file"]), cover_path=rel(r["cover"]),
                              duration=round(a1 - a0, 1), transcript=r["transcript"][:4000],
                              emotion=(r.get("emotion") or {}).get("score"), title=r["title"])
                    ok, why = hunter_gate(r, early)
                    if not ok:
                        db.update(con, "clips", cid, status="rejected", error=f"QC охотника: {why}")
                        continue
                    publish.export(con, cid, actor="clip-qa")
                    made += 1
                    db.log(con, "clip_ready", f"Охотник: клип #{cid} из записи эфира {name} ({hms(t)})", "archivist")
                except Exception as e:
                    db.update(con, "clips", cid, status="failed", error=str(e)[:600])
                finally:
                    src.unlink(missing_ok=True)
    return made


def targets(con, conf, only=None):
    """Offline channels with few fresh clips; priority list first, Buster always first for RU."""
    now = time.time()
    live = {c["login"] for c in json.loads(db.setting(con, "clipper_state") or "{}").get("channels", []) if c.get("live")}
    pri = ["buster"] + conf.get("priority", [])
    out = []
    for ch in conf["channels"]:
        if only and ch["login"] not in only:
            continue
        if not only:
            if ch["login"] in live:
                continue
            if now - float(db.setting(con, f"vodhunt_last_{ch['login']}") or 0) < MIN_GAP_H * 3600:
                continue
            n = con.execute("SELECT COUNT(*) FROM clips WHERE channel=? AND status IN ('approved','published') "
                            "AND created_at>?", (ch["login"], now - 86400)).fetchone()[0]
            if n >= 8:
                continue
        out.append(ch)
    return sorted(out, key=lambda c: pri.index(c["login"]) if c["login"] in pri else 99)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", nargs="*")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    while True:
        con = db.init()
        conf = publish.cfg()
        for ch in targets(con, conf, a.once or None):
            while db.setting(con, "kill_switch") == "on":          # идёт сборка лонга: интернет нужен ей
                time.sleep(60)
            db.set_setting(con, f"vodhunt_last_{ch['login']}", str(time.time()))
            db.log(con, "archivist", f"Охотник: ищу лучшие моменты в записях эфиров {ch['name']}", "archivist")
            try:
                n = hunt(con, conf, ch)
            except Exception as e:
                n = 0
                db.log(con, "error", f"Охотник {ch['name']}: {str(e)[:150]}", "archivist")
            db.log(con, "archivist", f"Охотник: {ch['name']} — {n} клипов из записей", "archivist")
            print(ch["login"], n, flush=True)
        con.close()
        if a.once is not None:
            break
        time.sleep(2 * 3600)


if __name__ == "__main__":
    main()
