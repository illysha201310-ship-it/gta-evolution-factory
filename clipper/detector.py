"""Chat seismograph: finds moments where chat reacts far above its own baseline.

score = (capped msg rate in the last WIN seconds / baseline rate of the previous 5 minutes) * (1 + hype share)
A burst opens when score >= threshold, follows the peak, closes when score drops; the clip is cut around
the burst start (chat reacts a few seconds AFTER the moment, so most of the clip is before it).
"""
import re
import threading
import time
from collections import Counter, deque

HYPE = re.compile(r"(KEKW|LULW?|OMEGALUL|ICANT|Pog|POGGERS|PogChamp|monkaS|WAYTOODANK|xdd|KEK|Aware|Clueless|"
                  r"EZ\b|GG\b|WTF|LMAO|LMFAO|LOL\b|OMG|NAHH+|BRO+\b|W{2,}\b|DEAD\b|CRAZY|INSANE|аха|хах|ору|ахуе|жест|пздц|капец|красав|\+\+\+?|\){3,}|!!!|😂|🤣|💀|🔥|😱|😳)", re.I)
REACT = re.compile(r"(KEKW|LULW?|OMEGALUL|ICANT|xdd|KEK|LMAO|LMFAO|LOL\b|DEAD\b|💀|😂|🤣|😭|аха|хах|ахах|ору|орну|ржу|"
                   r"угар|жест|пздц|капец|ахуе|WTF|NAHH+|OMG|CRAZY|INSANE|😱|😳|\){3,})", re.I)
HINT = re.compile(r"^(?:[@\w]+[ ,:]+)?(иди|жми|нажми|беги|стреляй|садись|возьми|бери|поверни|налево|направо|сзади|вперед|вперёд|"
                  r"назад|не\s+туда|туда|там|левее|правее|go\b|press|use\b|take\b|grab|turn|left|right|behind|run\b|shoot|"
                  r"jump|drive|look\b|check|open|follow|[EQFRGX]\b|клик|миникарт|map\b)", re.I)
VOTE = re.compile(r"^\W*(\d{1,3}|\w{1,2})\W*$")
BOTS = {"nightbot", "streamelements", "moobot", "fossabot", "wizebot", "streamlabs", "botrix", "sery_bot", "commanderroot"}
WIN = 8
BASE = 300


class Detector:
    def __init__(self, threshold=2.3, min_msgs=10, cooldown=75):
        self.msgs = deque()
        self.lock = threading.Lock()
        self.threshold, self.min_msgs, self.cooldown = threshold, min_msgs, cooldown
        self.burst = None
        self.last_burst_end = 0
        self.started = time.time()
        self.last = {"score": 0, "rate": 0, "baseline": 0, "hype": 0}
        self.minute_msgs = 0
        self.minute_peak = 0

    def add(self, ts, user, text):
        # bots, /me announcements and poll votes ("1", "2", "67", "ww") are not reactions
        if user.lower() in BOTS or text.startswith("\x01ACTION") or VOTE.match(text):
            return
        with self.lock:
            self.msgs.append((ts, user, text))
            self.minute_msgs += 1

    def _window(self, a, b):
        return [m for m in self.msgs if a <= m[0] < b]

    def step(self, now=None):
        """Call ~1/s. Returns a finished burst dict or None."""
        now = now or time.time()
        with self.lock:
            while self.msgs and self.msgs[0][0] < now - BASE - 60:
                self.msgs.popleft()
            win = self._window(now - WIN, now)
            base = self._window(now - BASE - 20, now - 20)
        per_user = Counter(u for _, u, _ in win)
        capped = sum(min(c, 2) for c in per_user.values())          # one spammer can't fake a burst
        rate = capped / WIN
        span = max(1, min(BASE, now - self.started - 20))
        baseline = max(len(base) / span, 0.15)
        hype = (sum(1 for m in win if HYPE.search(m[2])) / len(win)) if win else 0
        react = (sum(1 for m in win if REACT.search(m[2])) / len(win)) if win else 0
        hints = (sum(1 for m in win if HINT.search(m[2])) / len(win)) if win else 0
        texts = Counter(m[2].strip().lower()[:40] for m in win)
        pasta = (texts.most_common(1)[0][1] / len(win)) if win else 0      # same copypasta / spam line
        # backseat hints and copypasta are not a funny moment: they cancel the burst
        score = rate / baseline * (1 + hype) * (1 - min(0.9, hints * 1.5)) * (1 - min(0.8, max(0, pasta - 0.3)))
        self.last = {"score": round(score, 2), "rate": round(rate, 2), "baseline": round(baseline, 2), "hype": round(hype, 2),
                     "react": round(react, 2), "hints": round(hints, 2)}
        self.minute_peak = max(self.minute_peak, score)
        warm = now - self.started > 90
        if self.burst is None:
            if (warm and score >= self.threshold and len(win) >= self.min_msgs and len(per_user) >= 10
                    and react >= 0.2 and hints < 0.35 and now - self.last_burst_end > self.cooldown):
                self.burst = {"start": now - WIN / 2, "peak_ts": now, "peak": score, "rate": rate, "baseline": baseline,
                              "hype": react, "msgs": list(win)}
            return None
        b = self.burst
        if score > b["peak"]:
            b.update(peak=score, peak_ts=now, rate=rate, hype=max(b['hype'], react))
        b["msgs"].extend(m for m in win if m[0] > (b["msgs"][-1][0] if b["msgs"] else 0))
        if score < self.threshold * 0.6 or now - b["start"] > 30:
            self.burst = None
            self.last_burst_end = now
            texts = Counter(re.sub(r"\s+", " ", m[2]).strip()[:60] for m in b["msgs"])
            b["top"] = [t for t, _ in texts.most_common(8)]
            b["n_msgs"] = len(b["msgs"])
            b["n_users"] = len({m[1] for m in b["msgs"]})
            b["end"] = now
            del b["msgs"]
            return b
        return None

    def pop_minute(self):
        m, p = self.minute_msgs, self.minute_peak
        self.minute_msgs, self.minute_peak = 0, 0
        return m, p
