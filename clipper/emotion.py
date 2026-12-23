"""«Эмоции» agent: did the STREAMER actually react? (laugh, scream, jump, read chat and lose it)
— not just chat spamming while he plays focused.

Signals from the cut itself (all real measurements):
  * voice energy: loudest 1 s around the moment vs the clip's median loudness (dB) — screams/laughs spike;
  * facecam motion: how much the webcam picture moves around the moment vs before — laughing, leaning,
    hands on face; a focused player barely moves;
  * words: laughter / exclamations / reading chat or donations in the transcript.
Also returns the best timestamp for the B&W reaction cut (peak of face motion + voice).
"""
import re
import subprocess
import sys

import numpy as np

NOWIN = 0x08000000 if sys.platform == "win32" else 0
LAUGH_WORDS = re.compile(r"(ха-?ха|ахах|хах|аха|ору|бля|ебать|нихуя|пиздец|жесть|какого|что\?|чего\?|ааа+|ooo+|"
                         r"\bha(ha)+|\blmao|\bbro\b|what\?|no way|oh my god|bruh|nah+|let'?s go|ayo)", re.I)
CHAT_READ = re.compile(r"(чат|донат|пишут|пишет|прочитаю|читаю|\bchat\b|donat|super ?chat|someone said|he said)", re.I)


def _audio_db(video, sr=8000, hop=0.25):
    raw = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(video), "-ac", "1", "-ar", str(sr),
                          "-f", "s16le", "-"], capture_output=True, creationflags=NOWIN).stdout
    a = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    n = int(sr * hop)
    if len(a) < n * 8:
        return None
    a = a[: len(a) // n * n].reshape(-1, n)
    return 20 * np.log10(np.sqrt((a ** 2).mean(axis=1)) + 1.0)          # dB per 0.25 s


def _cam_motion(video, cam, fps=6):
    import cv2
    if not cam:
        return None
    x, y, w, h = cam
    cap = cv2.VideoCapture(str(video))
    step = max(1, int(round((cap.get(cv2.CAP_PROP_FPS) or 30) / fps)))
    prev, out, i = None, [], 0
    while True:
        ok = cap.grab()
        if not ok:
            break
        if i % step == 0:
            ok, fr = cap.retrieve()
            if not ok:
                break
            g = cv2.cvtColor(cv2.resize(fr[y:y + h, x:x + w], (96, 72)), cv2.COLOR_BGR2GRAY).astype(np.float32)
            out.append(0.0 if prev is None else float(np.abs(g - prev).mean()))
            prev = g
        i += 1
    cap.release()
    return (np.array(out), 1.0 / fps) if len(out) > 8 else None


def analyze(video, cam, length, burst_off, transcript=""):
    burst_off = burst_off if burst_off is not None else length * 0.6
    res = {"voice_db": 0.0, "motion": 0.0, "words": 0, "chat_read": False, "peak_t": max(1.0, burst_off - 1.2)}
    db = _audio_db(video)
    lo, hi = max(0.0, burst_off - 9), min(length, burst_off + 3)
    if db is not None:
        t = np.arange(len(db)) * 0.25
        win = db[(t >= lo) & (t <= hi)]
        if len(win) >= 4:
            peak = np.convolve(win, np.ones(4) / 4, mode="valid").max()        # loudest 1 s
            res["voice_db"] = round(float(peak - np.percentile(db, 75)), 1)
    m = _cam_motion(video, cam)
    if m and m[0] is not None:
        mv, dt = m
        t = np.arange(len(mv)) * dt
        near = mv[(t >= lo) & (t <= hi)]
        before = mv[t < lo] if (t < lo).sum() >= 6 else mv
        if len(near):
            res["motion"] = round(float(np.percentile(near, 90) / (np.median(before) + 0.5)), 2)
            k = int(np.argmax(np.where((t >= lo) & (t <= hi), mv, -1)))
            res["peak_t"] = round(max(0.5, min(length - 2.0, t[k] - 0.4)), 2)
    res["words"] = len(LAUGH_WORDS.findall(transcript or ""))
    res["chat_read"] = bool(CHAT_READ.search(transcript or ""))
    # one number 0..10: how emotional the streamer was
    score = min(4.0, max(0.0, res["voice_db"] - 2) * 0.8) + min(4.0, max(0.0, res["motion"] - 1.3) * 2.0) \
        + min(2.0, res["words"] * 0.7) + (1.0 if res["chat_read"] else 0)
    res["score"] = round(score, 2)
    return res
