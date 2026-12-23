"""OBSCURA: Shorts из наших же длинных роликов — лучшие 35–50 с с сильным хуком → трафик на длинное видео.
Стиль (референс владельца): крупный хук сверху, кинетичные субтитры, в конце «FULL STORY ▶ on channel».
    python -m clipper.obscura_shorts prepare WhpSsSD-mLU [ещё id...]   # скачать + нарезать 2 Shorts с каждого
    python -m clipper.obscura_shorts upload                            # в отложку на канал OBSCURA (2 в день)
"""
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db  # noqa: E402

OUT = ROOT / "media" / "obscura"
HOOK = re.compile(r"\$|\d|billion|trillion|million|secret|nobody|never|no one|hidden|why|how|truth|actually|lie|"
                  r"control|own|watch|track|escape|danger|illegal|banned|every|you|your", re.I)
FF = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]


def download(vid):
    d = OUT / vid
    d.mkdir(parents=True, exist_ok=True)
    if not list(d.glob("src.*mp4")):
        subprocess.run([sys.executable, "-m", "yt_dlp", "-q", "-f", "bv*[height<=720][ext=mp4]+ba[ext=m4a]/b[height<=720]",
                        "--merge-output-format", "mp4", "--write-auto-subs", "--sub-langs", "en.*,en", "--sub-format", "vtt",
                        "-o", "src.%(ext)s", f"https://www.youtube.com/watch?v={vid}"], cwd=d, check=True)
    return d


def cues(vtt):
    out, last = [], ""
    txt = vtt.read_text(encoding="utf-8", errors="ignore")
    for m in re.finditer(r"(\d+):(\d+):([\d.]+) --> (\d+):(\d+):([\d.]+)[^\n]*\n(.*?)(?:\n\n|\Z)", txt, re.S):
        t0 = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
        t1 = int(m[4]) * 3600 + int(m[5]) * 60 + float(m[6])
        line = re.sub(r"<[^>]+>|\[[a-zA-Z ]+\]", "", m[7]).strip().split("\n")[-1].strip()
        line = re.sub(r"\s{2,}", " ", line)
        if line and line != last and (t1 - t0) > 0.05:
            out.append((t0, t1, line))
            last = line
    return out


def pick(cs, dur, n=2, length=42.0):
    """окна ~42 с с максимальной «хуковостью»; старт — с начала фразы, не первые 20 с и не титры"""
    best = []
    for i, (t0, _, line) in enumerate(cs):
        if t0 < 20 or t0 + length > dur - 25:
            continue
        win = [c for c in cs[i:] if c[0] < t0 + length]
        text = " ".join(c[2] for c in win)
        score = len(HOOK.findall(text)) + 3 * len(HOOK.findall(line))      # первая фраза = хук важнее всего
        best.append((score, t0, line, text))
    best.sort(reverse=True)
    chosen = []
    for sc, t0, line, text in best:
        if all(abs(t0 - c[1]) > 90 for c in chosen):
            chosen.append((sc, t0, line, text))
        if len(chosen) == n:
            break
    return chosen


def ass_time(t):
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def render(d, k, t0, hook, cs, length=42.0):
    win = [(max(0, a - t0), min(length, b - t0), s) for a, b, s in cs if a < t0 + length and b > t0]
    ass = ["[Script Info]", "ScriptType: v4.00+", "PlayResX: 1080", "PlayResY: 1920", "WrapStyle: 0", "", "[V4+ Styles]",
           "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
           "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
           "Style: Sub,Impact,92,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,7,2,2,60,60,520,1",
           "Style: Hook,Impact,100,&H0050E2FF,&H0050E2FF,&H00180A0A,&H64000000,-1,0,0,0,100,100,0,0,1,9,3,8,60,60,190,1",
           "Style: End,Impact,96,&H00FFFFFF,&H00FFFFFF,&H008800FF,&H64000000,-1,0,0,0,100,100,0,0,1,9,3,5,60,60,0,1", "",
           "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    hook_wrapped = re.sub(r"(.{1,18})(\s|$)", r"\1\\N", hook.upper()).rstrip("\\N")
    ass.append(f"Dialogue: 1,{ass_time(0)},{ass_time(length - 2.5)},Hook,,0,0,0,,{hook_wrapped}")
    for a, b, s in win:
        words = s.upper().split()
        for j in range(0, len(words), 4):                      # 3–4 слова на экране — кинетичный ритм
            seg = words[j:j + 4]
            sa = a + (b - a) * j / max(1, len(words))
            sb = a + (b - a) * min(len(words), j + 4) / max(1, len(words))
            if sb - sa >= 0.08:                            # событие нулевой длины ломает libass (пропадал хук)
                ass.append(f"Dialogue: 0,{ass_time(sa)},{ass_time(sb)},Sub,,0,0,0,,{' '.join(seg)}")
    ass.append(f"Dialogue: 2,{ass_time(length - 2.5)},{ass_time(length)},End,,0,0,0,,FULL STORY ▶\\NON THE CHANNEL")
    (d / f"s{k}.ass").write_text("\n".join(ass), encoding="utf-8")
    src = next(d.glob("src*.mp4")).name
    flt = ("[0:v]split[a][b];[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=30:3,"
           "eq=brightness=-0.25[bg];[b]scale=1080:-2[fg];[bg][fg]overlay=0:(H-h)/2-60[v0];"
           f"[v0]subtitles=s{k}.ass[v]")
    subprocess.run(FF + ["-ss", f"{t0:.2f}", "-t", f"{length}", "-i", src, "-filter_complex", flt, "-map", "[v]", "-map", "0:a",
                         "-c:v", "h264_nvenc", "-cq", "21", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
                         f"short{k}.mp4"], cwd=d, check=True)
    return d / f"short{k}.mp4"


def prepare(con, vids):
    meta = json.loads(db.setting(con, "obscura_shorts") or "[]")
    have = {(m["vid"], m["k"]) for m in meta}
    for vid in vids:
        d = download(vid)
        vtt = next(iter(sorted(d.glob("*.vtt"))), None)
        if not vtt:
            print(vid, "нет субтитров")
            continue
        cs = cues(vtt)
        dur = cs[-1][1] if cs else 0
        for k, (sc, t0, line, text) in enumerate(pick(cs, dur)):
            if (vid, k) in have:
                continue
            hook = " ".join(re.sub(r"[^\w\s$%'-]", "", line).split()[:9])
            f = render_dynamic(d, k, t0, hook, cs)
            meta.append({"vid": vid, "k": k, "t0": round(t0, 1), "hook": hook, "file": str(f.relative_to(ROOT)),
                         "score": sc, "uploaded": None})
            print(vid, k, f"{t0:.0f}s", sc, hook)
            db.set_setting(con, "obscura_shorts", json.dumps(meta, ensure_ascii=False))
    db.set_setting(con, "obscura_shorts", json.dumps(meta, ensure_ascii=False))
    return meta


def upload(con, per_day=2):
    from clipper import youtube_agent as y
    from googleapiclient.http import MediaFileUpload
    yt = y.api("obscura")
    meta = json.loads(db.setting(con, "obscura_shorts") or "[]")
    titles = {}
    try:
        for v in json.loads(db.setting(con, "yt_stats_obscura") or "[]"):
            titles[v["id"]] = v["title"]
    except Exception:
        pass
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("Europe/Berlin")
    day = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    slots = [day + timedelta(days=i // per_day, hours=(0.5 if i % per_day == 0 else 2.5)) for i in range(40)]
    # анти-спам: не больше 2 Shorts в любой день (считаем по Берлину, формат времени любой)
    def _dt(a):
        return datetime.fromisoformat(a.replace("Z", "+00:00")).astimezone(tz)
    used_at = [_dt(m["uploaded"]["at"]) for m in meta if m.get("uploaded")]
    per = {}
    for d in used_at:
        per[d.date()] = per.get(d.date(), 0) + 1
    free = []
    for s_ in slots:
        if s_ <= datetime.now(tz) + timedelta(hours=1) or any(abs((s_ - u).total_seconds()) < 3600 for u in used_at):
            continue
        if per.get(s_.date(), 0) >= 2:
            continue
        per[s_.date()] = per.get(s_.date(), 0) + 1
        free.append(s_)
    n = 0
    for m in sorted(meta, key=lambda m: -m["score"]):
        if m.get("uploaded") or m.get("skip") or not free:
            continue
        at = free.pop(0)
        full = f"https://youtu.be/{m['vid']}" if m.get("vid") else ""
        title = (m["hook"][:80] + " #shorts").strip()
        from clipper.promo import add as _promo
        _base = m.get("desc") or ("Full story: " + full + chr(10) + chr(10) + "#shorts #obscura #documentary #tech")
        m["desc"] = _promo(con, "obscura", _base, "en")
        body = {"snippet": {"title": title, "categoryId": "27", "defaultLanguage": "en",
                            "description": m.get("desc") or f"Full story ▶ {full}\n{titles.get(m.get('vid'), '')}\n\n#shorts #obscura #documentary #tech",
                            "tags": ["shorts", "documentary", "tech", "ai", "obscura"]},
                "status": {"privacyStatus": "private", "publishAt": at.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ"),
                           "selfDeclaredMadeForKids": False}}
        try:
            r = yt.videos().insert(part="snippet,status", body=body,
                                   media_body=MediaFileUpload(str(ROOT / m["file"]), resumable=True, chunksize=8 * 1024 * 1024))
            resp = None
            while resp is None:
                _, resp = r.next_chunk()
        except Exception as e:
            print("upload stop:", str(e)[:150])
            break
        m["uploaded"] = {"id": resp["id"], "at": at.isoformat()}
        try:                                       # воронка в лонг: комментарий со ссылкой
            from company import db as _db
            lu = (f"https://youtu.be/{m['vid']}" if m.get("vid") else None) or _db.setting(con, "obscura_latest_long")
            if lu:
                yt.commentThreads().insert(part="snippet", body={"snippet": {"videoId": resp["id"], "topLevelComment": {
                    "snippet": {"textOriginal": f"▶ The full documentary is here: {lu}"}}}}).execute()
        except Exception as e:
            print("comment:", str(e)[:100])
        n += 1
        print("OK", resp["id"], at.strftime("%d.%m %H:%M"), title)
        db.set_setting(con, "obscura_shorts", json.dumps(meta, ensure_ascii=False))
    db.log(con, "published", f"OBSCURA: {n} Shorts из длинных роликов поставлены в отложку (ссылка на полное видео в описании)",
           "mgr-obscura")
    return n


def rehook(con, vid, k, hook):
    """хук пишет Claude (по смыслу фрагмента) → перерендер Shorts с этим хуком"""
    meta = json.loads(db.setting(con, "obscura_shorts") or "[]")
    d = OUT / vid
    cs = cues(next(iter(sorted(d.glob("*.vtt")))))
    for m in meta:
        if m["vid"] == vid and m["k"] == k and not m.get("uploaded"):
            render_dynamic(d, k, m["t0"], hook, cs)
            m["hook"] = hook
    db.set_setting(con, "obscura_shorts", json.dumps(meta, ensure_ascii=False))


# ---------- v2: динамичный монтаж — смена кадра каждые ~2.5 с, лучшие кадры со всего ролика ----------
SHOT = 2.5


def scenes(d):
    cache = d / "scenes.json"
    if cache.exists():
        return json.loads(cache.read_text())
    src = next(d.glob("src*.mp4")).name
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", src, "-vf", "scale=320:-2,select='gt(scene,0.3)',showinfo",
                        "-an", "-f", "null", "-"], cwd=d, capture_output=True, text=True, errors="ignore")
    ts = [float(x) for x in re.findall(r"pts_time:([\d.]+)", r.stderr)]
    # оценка кадра: резкость × нормальная яркость (не тёмный/не засвеченный, не размытый титр)
    import cv2
    cap = cv2.VideoCapture(str((d / src).relative_to(ROOT)))
    out = []
    for t in ts:
        cap.set(cv2.CAP_PROP_POS_MSEC, (t + 0.4) * 1000)
        ok, fr = cap.read()
        if not ok:
            continue
        g = cv2.cvtColor(cv2.resize(fr, (320, 180)), cv2.COLOR_BGR2GRAY)
        sharp, bright = cv2.Laplacian(g, cv2.CV_64F).var(), g.mean()
        hsv = cv2.cvtColor(cv2.resize(fr, (320, 180)), cv2.COLOR_BGR2HSV)
        col = hsv[..., 1].mean()
        out.append([round(t + 0.4, 2), round(sharp * (1 if 45 < bright < 210 else 0.3) * (0.6 + col / 255), 1)])
    cap.release()
    cache.write_text(json.dumps(out))
    return out


def pick_shots(sc, t0, length, dur):
    n = int(length // SHOT) + 1
    near = [s for s in sc if t0 - 150 < s[0] < t0 + length + 150 and s[0] < dur - 30]
    near = sorted(sorted(near, key=lambda s: -s[1])[:n], key=lambda s: s[0])        # лучшие рядом, по порядку сюжета
    if len(near) < n:
        rest = sorted([s for s in sc if s not in near and 15 < s[0] < dur - 30], key=lambda s: -s[1])
        near += rest[:n - len(near)]
    # не два кадра из одной сцены подряд
    out, last = [], -99
    for s in near:
        if s[0] - last > 1.5:
            out.append(s[0])
            last = s[0]
    while len(out) < n and sc:
        out.append(sc[len(out) % len(sc)][0])
    return out[:n]


def render_dynamic(d, k, t0, hook, cs, length=42.0):
    src = next(d.glob("src*.mp4")).name
    cache_dur = cs[-1][1] if cs else t0 + length + 60
    shots = pick_shots(scenes(d), t0, length, cache_dur)
    parts = []
    for i, st in enumerate(shots):
        dirx = 1 if i % 2 == 0 else -1
        zoom = 2150 + (i % 3) * 120                       # разный масштаб — ощущение разных планов
        flt = (f"crop=iw:ih*0.80:0:0,scale=-2:{zoom},crop=1080:1920:x='(iw-ow)/2+{dirx}*(t/{SHOT}-0.5)*170':y='(ih-oh)/2',"
               f"eq=contrast=1.08:saturation=1.15,fps=30,setsar=1")
        p = f"shot{k}_{i}.mp4"
        subprocess.run(FF + ["-ss", f"{st:.2f}", "-t", f"{SHOT}", "-i", src, "-vf", flt, "-an", "-c:v", "h264_nvenc",
                             "-cq", "22", p], cwd=d, check=True)
        parts.append(p)
    (d / f"list{k}.txt").write_text("".join(f"file '{p}'\n" for p in parts), encoding="utf-8")
    subprocess.run(FF + ["-f", "concat", "-safe", "0", "-i", f"list{k}.txt", "-c", "copy", f"broll{k}.mp4"], cwd=d, check=True)
    # субтитры/хук те же, что в v1 (ASS), поверх динамичного видео; звук — рассказчик из выбранного окна
    render_ass_only(d, k, hook, cs, t0, length)
    subprocess.run(FF + ["-i", f"broll{k}.mp4", "-ss", f"{t0:.2f}", "-t", f"{length}", "-i", src, "-filter_complex",
                         f"[0:v]trim=0:{length},setpts=PTS-STARTPTS,subtitles=s{k}.ass[v]", "-map", "[v]", "-map", "1:a",
                         "-c:v", "h264_nvenc", "-cq", "20", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart",
                         f"short{k}.mp4"], cwd=d, check=True)
    for p in parts + [f"broll{k}.mp4", f"list{k}.txt"]:
        (d / p).unlink(missing_ok=True)
    return d / f"short{k}.mp4"


def render_ass_only(d, k, hook, cs, t0, length):
    """пишет s{k}.ass как render(), без рендера видео"""
    import types
    real_run = subprocess.run
    subprocess.run = lambda *a, **kw: types.SimpleNamespace(returncode=0)
    try:
        render(d, k, t0, hook, cs, length)
    finally:
        subprocess.run = real_run


def rebuild_all(con):
    meta = json.loads(db.setting(con, "obscura_shorts") or "[]")
    for m in meta:
        d = OUT / m["vid"]
        cs = cues(next(iter(sorted(d.glob("src.en.vtt")))) if list(d.glob("src.en.vtt")) else next(iter(sorted(d.glob("*.vtt")))))
        render_dynamic(d, m["k"], m["t0"], m["hook"], cs)
        m["v"] = 2
        print("v2", m["vid"], m["k"], m["hook"])
        db.set_setting(con, "obscura_shorts", json.dumps(meta, ensure_ascii=False))


if __name__ == "__main__":
    con = db.init()
    if sys.argv[1] == "prepare":
        prepare(con, sys.argv[2:])
    elif sys.argv[1] == "upload":
        upload(con)
