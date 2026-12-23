"""Начало с пика: первые 1,4 с ролика — самый громкий момент из его второй части (крик, смех), потом ролик идёт с начала.

Гипотеза с 17.12.2026 для GTA- и EN/RU-каналов (не Dota: там уже идёт сравнение двух стилей). Половина роликов с пиком,
половина без. Метка — peak.json рядом с клипом, {"peak": true/false}. Итог считает radar_keeper.

Слова не переставляются внутри рассказа: тизер короткий, тот же момент целиком звучит потом на своём месте.
"""
import json
import subprocess
from pathlib import Path

LEN, MAX_TOTAL = 1.4, 59.0
NOWIN = 0x08000000


def loud_spot(video, end=None):
    """end — искать только до этой секунды (у микса: первый момент, к нему относится надпись). (начало, сила) самого громкого отрезка во второй части; None — явного пика нет"""
    import numpy as np
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                       capture_output=True, creationflags=NOWIN)
    x = np.frombuffer(r.stdout, np.int16).astype(np.float32)
    x = x[:int(end * 16000)] if end else x
    step = 800                                         # 50 мс
    if len(x) < step * 200:                            # короче 10 с: тизер не нужен
        return None
    e = np.sqrt((x[:len(x) // step * step].reshape(-1, step) ** 2).mean(1) + 1)
    w = int(LEN / 0.05)
    run = np.convolve(e, np.ones(w) / w, "valid")
    run = run[:int(len(e) * 0.88)]                    # самый конец не берём: это развязка
    lo = max(int(4 / 0.05), int(len(e) * 0.35))
    if len(run) <= lo + 2:
        return None
    i = lo + int(run[lo:].argmax())
    power = float(run[i] / np.median(run))
    if power < 1.25:                                   # ровный разговор: громкого момента нет
        return None
    a, b = max(lo, i - 5), min(len(run) - 1, i + 5)    # сдвигаем начало в самую тихую точку рядом, чтобы не резать слово
    i = a + int(e[a:b + 1].argmin())
    return i * 0.05, power


def prepend(video, spot, png=None):
    """поставить тизер перед роликом (файл заменяется); png — надпись поверх тизера"""
    video = Path(video)
    tmp = video.with_name(video.stem + "_peak.mp4")
    a, b = spot, spot + LEN
    fc = (f"[0:v]split=2[x][y];[x]trim={a:.2f}:{b:.2f},setpts=PTS-STARTPTS[t0];[y]setpts=PTS-STARTPTS[m];"
          + ("[t0][1:v]overlay=0:0[t];" if png else "[t0]null[t];")
          + f"[0:a]asplit=2[p][q];[p]atrim={a:.2f}:{b:.2f},asetpts=PTS-STARTPTS,afade=t=in:d=0.02,afade=t=out:st={LEN - 0.06:.2f}:d=0.06[ta];"
          f"[q]asetpts=PTS-STARTPTS[ma];[t][ta][m][ma]concat=n=2:v=1:a=1[v0][a];[v0]setsar=1,format=yuv420p[v]")
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(video)] + (["-i", str(png)] if png else []) + [
        "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-c:v", "h264_nvenc", "-preset", "p6", "-cq", "19", "-maxrate", "14M",
        "-bufsize", "28M", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", str(tmp)]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=NOWIN)
    if r.returncode or not tmp.exists() or tmp.stat().st_size < 100_000:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("тизер не собрался: " + (r.stderr or "")[-200:])
    tmp.replace(video)


def apply(video, out_dir, on, total, png=None, end=None):
    """для монтажа: on — эта половина получает пик. Ошибка не ломает ролик, он остаётся обычным"""
    mark = {"peak": False}
    try:
        s = loud_spot(video, end)
        mark["spot"] = round(s[0], 2) if s else None   # обычная половина тоже помнит, был ли пик: сравниваем сопоставимое
        if on and s and total + LEN <= MAX_TOTAL:
            prepend(video, s[0], png)
            mark["peak"] = True
    except Exception as e:  # noqa: BLE001
        mark["error"] = str(e)[:200]
    (Path(out_dir) / "peak.json").write_text(json.dumps(mark), encoding="utf-8")
    return mark["peak"]
