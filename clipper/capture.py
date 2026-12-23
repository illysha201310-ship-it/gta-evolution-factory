"""Rolling live buffer: streamlink -> ffmpeg segmenter. Segment file names carry wall-clock start time,
so a chat timestamp maps straight onto the video. Old segments are deleted (buffer_sec)."""
import json
import subprocess
import sys
import time
from pathlib import Path

NOWIN = 0x08000000 if sys.platform == "win32" else 0


def live_info(login, timeout=40):
    """Returns metadata dict if the channel is live, else None. Read-only, no account."""
    try:
        r = subprocess.run([sys.executable, "-m", "streamlink", "--json", f"twitch.tv/{login}"],
                           capture_output=True, text=True, encoding="utf-8", timeout=timeout, creationflags=NOWIN)
        d = json.loads(r.stdout or "{}")
    except (subprocess.TimeoutExpired, json.JSONDecodeError, OSError):
        return None
    if not d.get("streams"):
        return None
    md = d.get("metadata") or {}
    return {"title": md.get("title"), "category": md.get("category"), "author": md.get("author")}


def seg_start(p):
    return time.mktime(time.strptime(p.stem, "%Y%m%d-%H%M%S"))


class Capture:
    def __init__(self, login, buf_dir, quality, seg_sec=4, keep_sec=480):
        self.login, self.quality, self.seg_sec, self.keep_sec = login, quality, seg_sec, keep_sec
        self.dir = Path(buf_dir) / login
        self.dir.mkdir(parents=True, exist_ok=True)
        self.sl = self.ff = None
        self.started = None

    def start(self):
        for old in self.dir.glob("*.ts"):
            try:
                old.unlink(missing_ok=True)
            except PermissionError:      # a writer from a previous run still holds it; prune() gets it later
                pass
        self.sl = subprocess.Popen([sys.executable, "-m", "streamlink", "--twitch-disable-ads", "--twitch-low-latency",
                                    "--stdout", f"twitch.tv/{self.login}", self.quality],
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NOWIN)
        self.ff = subprocess.Popen(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", "pipe:0", "-map", "0:v:0",
                                    "-map", "0:a:0", "-c", "copy", "-f", "segment", "-segment_time", str(self.seg_sec),
                                    "-reset_timestamps", "1", "-strftime", "1", str(self.dir / "%Y%m%d-%H%M%S.ts")],
                                   stdin=self.sl.stdout, stderr=subprocess.DEVNULL, creationflags=NOWIN)
        self.started = time.time()

    def health(self, win=60):
        """(realtime ratio over the last `win` s, Mbps, seconds since the newest segment was written).
        ratio < 1 means the download is slower than the stream -> holes in clips."""
        now, segs = time.time(), self.segments()
        span = min(win, now - (self.started or now) - 10)
        if span < 30 or not segs:
            return None
        recent = [p for t, p in segs if t >= now - span]
        try:
            mb = sum(p.stat().st_size for p in recent) * 8 / span / 1e6
            age = now - segs[-1][1].stat().st_mtime
        except OSError:
            return None
        return len(recent) * self.seg_sec / span, mb, age

    def alive(self):
        return bool(self.ff and self.ff.poll() is None and self.sl and self.sl.poll() is None)

    def stop(self):
        for p in (self.sl, self.ff):
            if p and p.poll() is None:
                p.kill()
        self.sl = self.ff = None

    def segments(self):
        out = []
        for p in sorted(self.dir.glob("*.ts")):
            try:
                out.append((seg_start(p), p))
            except ValueError:
                pass
        return out

    def prune(self):
        segs = self.segments()
        for t, p in segs[:-2]:
            if t < time.time() - self.keep_sec:
                try:
                    p.unlink(missing_ok=True)
                except OSError:          # still held by a writer / OneDrive; next prune gets it
                    pass

    def covered_until(self):
        segs = self.segments()
        return segs[-1][0] if segs else 0   # the newest segment is still being written

    def window(self, a, b):
        """Segments overlapping [a,b] -> (paths, offset of a inside the first one)."""
        segs = self.segments()
        pick = []
        for i, (t, p) in enumerate(segs):
            nxt = segs[i + 1][0] if i + 1 < len(segs) else t + self.seg_sec
            if t < b and nxt > a:
                pick.append((t, p))
        if not pick:
            return [], 0
        return [p for _, p in pick], max(0.0, a - pick[0][0])
