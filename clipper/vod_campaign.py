"""VOD campaigns (e.g. SypherPK $2/1K: only the Nov-15 VODs of Sypher, Replays, Maddynf).

No live chat here, so moments are found by sound: we download only the AUDIO of the allowed time range, find the
loudest sustained reactions (screams, laughter, hype), then download just those ~32 s of video and edit them.
    python -m clipper.vod_campaign [--per-vod 6]
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db  # noqa: E402
from clipper import editor, publish  # noqa: E402

NOWIN = 0x08000000 if sys.platform == "win32" else 0
WORK = ROOT / "media" / "vodcamp"
LOGIN = {"Sypher": "sypherpk", "Replays": "replays", "Maddynf": "maddynf"}


def hms(t):
    t = int(t)
    return f"{t // 3600:02d}:{t % 3600 // 60:02d}:{t % 60:02d}"


def secs(s):
    h, m, x = (int(v) for v in s.split(":"))
    return h * 3600 + m * 60 + x


def ytdlp(args, timeout=3600):
    return subprocess.run([sys.executable, "-m", "yt_dlp", "--no-warnings", "--force-overwrites"] + args,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, creationflags=NOWIN)


def peaks(audio, n, start_s):
    raw = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(audio), "-ac", "1", "-ar", "8000",
                          "-f", "s16le", "-"], capture_output=True, creationflags=NOWIN).stdout
    a = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    hop = 4000                                                     # 0.5 s
    a = a[: len(a) // hop * hop].reshape(-1, hop)
    db_ = 20 * np.log10(np.sqrt((a ** 2).mean(axis=1)) + 1)
    sm = np.convolve(db_, np.ones(4) / 4, mode="same")              # 2 s energy
    base = np.convolve(db_, np.ones(240) / 240, mode="same")        # 2 min local level
    score = sm - base
    picked = []
    for i in np.argsort(-score):
        t = i * 0.5
        if t < 25 or any(abs(t - p) < 150 for p, _ in picked):
            continue
        picked.append((t, float(score[i])))
        if len(picked) >= n:
            break
    return [(start_s + t, s) for t, s in sorted(picked)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-vod", type=int, default=6)
    a = ap.parse_args()
    conf = publish.cfg()
    con = db.init()
    camp = next(k for k in conf["campaigns"] if k.get("type") == "vod")
    WORK.mkdir(parents=True, exist_ok=True)
    for v in camp["vods"]:
        who, login = v["who"], LOGIN.get(v["who"], v["who"].lower())
        s0, s1 = secs(v["start"]), secs(v["end"])
        audio = WORK / f"{login}_audio.m4a"
        r = ytdlp(["-f", "bestaudio/audio_only/worst", "--download-sections", f"*{v['start']}-{v['end']}", "-o", str(audio),
                   v["url"]])
        if not audio.exists():
            db.log(con, "error", f"VOD-кампания: не скачался звук {who}: {r.stderr[-200:]}", "archivist")
            continue
        for t, sc in peaks(audio, a.per_vod, s0):
            if con.execute("SELECT 1 FROM clips WHERE source_id=?", (f"vodcamp:{login}:{int(t)}",)).fetchone():
                continue
            a0, a1 = max(s0, t - 22), min(s1, t + 10)
            src = WORK / f"{login}_{int(t)}.mp4"
            ytdlp(["-f", "best[height<=720]/best", "--download-sections", f"*{hms(a0)}-{hms(a1)}", "-o", str(src), v["url"]],
                  timeout=900)
            if not src.exists():
                continue
            title = f"{who}, Replays & Maddynf went crazy" if who == "Sypher" else f"{who} & Sypher went crazy"
            cid = db.insert(con, "clips", channel=login, streamer=who, category="Fortnite (UEFN)", lang="en",
                            stream_title=camp["name"], burst_ts=t, clip_start=a0, clip_end=a1, score=round(sc, 2),
                            n_msgs=0, n_users=0, top_msgs=[f"всплеск звука +{sc:.1f} dB"], title=title, status="rendering",
                            source_id=f"vodcamp:{login}:{int(t)}")
            try:
                r = editor.make_clip([src], 0, a1 - a0, ROOT / "media" / "clips" / f"{cid:05d}_{login}", title,
                                     f"twitch.tv/{login}", "", conf.get("whisper_model", "small"), burst_off=t - a0, lang="en",
                                     title_fn=lambda ph, w=who: f"{w}: “{ph}”" if ph else None, banner=None, ads=None)
                rel = lambda p: str(Path(p).relative_to(ROOT)).replace("\\", "/")
                db.update(con, "clips", cid, file_path=rel(r["file"]), cover_path=rel(r["cover"]), duration=round(a1 - a0, 1),
                          transcript=r["transcript"][:4000], emotion=(r.get("emotion") or {}).get("score"), title=r["title"])
                publish.export(con, cid, actor="clip-qa")
                db.log(con, "clip_ready", f"VOD-кампания SypherPK: клип #{cid} ({who}, {hms(t)})", "archivist")
            except Exception as e:
                db.update(con, "clips", cid, status="failed", error=str(e)[:600])
            src.unlink(missing_ok=True)
        audio.unlink(missing_ok=True)
    print("done")


if __name__ == "__main__":
    main()
