"""Clip Editor: cuts the moment out of the live buffer and builds a 9:16 short:
blurred background, full 16:9 stream in the middle (facecam stays visible), hook title on top,
streamer credit, word-by-word subtitles from Whisper (mat masked for advertisers)."""
import json
import random
import re
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from factory.graphics import F_HEAD, F_UI, NOW, PINK, W, H, font, pill, text_block  # noqa: E402

NOWIN = 0x08000000 if sys.platform == "win32" else 0
FG_H = 960                       # game height in the 9:16 frame when there is no facecam (center crop)
VID_Y = (1920 - FG_H) // 2
MAT = re.compile(r"(\w*х[уy][йияеёю]\w*|\w*п[иi]зд\w*|\b(?:на|по|от|отъ|за|вы|у|съ|разъ|до|при|об|въ|подъ)?[её]б[аеуиыл]\w*|\bбля\w*|\bсук[аи]\w*|\bмуд[аи]\w*|\w*пид[оа]р\w*|\bзалуп\w*|\w*fuck\w*|\bshit\w*|\bbitch\w*|\bnigg\w*|\bcunt\w*|\bdick\w*|\bpuss(?:y|ies)\b|\bfaggot\w*|\bretard\w*)", re.I)
_whisper = None


def sh(cmd):
    if cmd and cmd[0] == "ffmpeg":       # keep the laptop responsive: cap filter threads
        cmd = ["ffmpeg", "-filter_threads", "2", "-filter_complex_threads", "2"] + cmd[1:]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=NOWIN)
    if r.returncode:
        raise RuntimeError(r.stderr[-800:])
    return r.stdout


def mask(w):
    return MAT.sub(lambda m: m.group(0)[0] + "*" * (len(m.group(0)) - 1), w)


def _cuda_dlls():
    """faster-whisper needs cuBLAS/cuDNN DLLs; they come from the nvidia-* pip wheels."""
    import os
    try:
        import nvidia
    except ImportError:
        return
    for base in nvidia.__path__:
        for sub in ("cublas", "cudnn", "cuda_nvrtc"):
            b = Path(base) / sub / "bin"
            if b.is_dir():
                os.add_dll_directory(str(b))
                os.environ["PATH"] = str(b) + os.pathsep + os.environ.get("PATH", "")


def _load(model, device):
    if device == "cuda":
        _cuda_dlls()
    from faster_whisper import WhisperModel
    return WhisperModel(model, device=device, compute_type="float16" if device == "cuda" else "int8")


def transcribe(wav, model="small", lang="ru"):
    global _whisper
    for attempt in ("cuda", "cpu"):
        try:
            if _whisper is None or attempt == "cpu":
                _whisper = _load(model, attempt)
            segs, _ = _whisper.transcribe(str(wav), language=lang, word_timestamps=True, vad_filter=True)
            return [{"w": w.word.strip(), "s": w.start, "e": w.end}
                    for s in segs for w in (s.words or []) if w.word.strip()]
        except Exception:
            if attempt == "cpu":
                raise
    return []


def ass_from_words(words, path):
    head = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
            "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
            "MarginR, MarginV, Encoding\n"
            "Style: C,Impact,84,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,0,0,0,0,100,100,1,0,1,7,3,8,60,60,1290,1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")

    def t(x):
        return f"{int(x // 3600)}:{int(x % 3600 // 60):02d}:{x % 60:05.2f}"

    chunks, cur = [], []
    for w in words:
        trial = " ".join(x["w"] for x in cur + [w])
        if cur and (len(trial) > 18 or len(cur) >= 3 or w["s"] - cur[-1]["e"] > 0.6):
            chunks.append(cur)
            cur = []
        cur.append(w)
    if cur:
        chunks.append(cur)
    clean = lambda s: mask(s).upper().strip(".,!?…")
    ev = []
    for ci, ch in enumerate(chunks):
        nxt = chunks[ci + 1][0]["s"] if ci + 1 < len(chunks) else ch[-1]["e"] + 0.35
        end_chunk = min(ch[-1]["e"] + 0.35, nxt)
        for i, w in enumerate(ch):
            a = w["s"]
            b = ch[i + 1]["s"] if i + 1 < len(ch) else end_chunk
            if b - a < 0.05:
                continue
            txt = " ".join(("{\\c&H00E6FF&}" + clean(x["w"]) + "{\\c&HFFFFFF&}") if j == i else clean(x["w"])
                           for j, x in enumerate(ch))
            ev.append(f"Dialogue: 0,{t(a)},{t(b)},C,,0,0,0,,{txt}")
    Path(path).write_text(head + "\n".join(ev) + "\n", encoding="utf-8")
    return len(ev)



def no_emoji(t):
    """Fonts used for burned-in text have no emoji glyphs (they render as boxes)."""
    import re as _r
    return _r.sub(r"[🀀-🿿☀-➿️‍]", "", t or "").strip()

def overlay_png(path, title, credit, category=""):
    title = no_emoji(title)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = font(F_HEAD, 96 if len(title) < 26 else 80)
    # count wrapped lines so the title sits right above the video
    lines, cur = 1, ""
    for word in title.upper().split():
        trial = (cur + " " + word).strip()
        if d.textlength(trial, font=f) > W - 120 and cur:
            lines, cur = lines + 1, word
        else:
            cur = trial
    y = VID_Y - 40 - lines * (f.size + 8)
    text_block(d, title.upper(), f, W - 120, max(230, y), stroke=4)
    pill(d, 0, VID_Y + FG_H + 22, credit, font(F_UI, 40), PINK + (240,), fg=(255, 255, 255), center=True)
    if category:
        pill(d, 0, 150, category.upper()[:28], font(F_UI, 34), NOW + (220,), center=True)
    img.save(path)


def detect_facecam(video, length):
    """Finds a streamer facecam overlay: a face that sits in the same corner-ish spot across the clip.
    Returns (x, y, w, h) of the cam region in source pixels, or None (in-game faces move, so they fail the check)."""
    try:
        import cv2
    except ImportError:
        return None
    model = Path(__file__).resolve().parent / "models" / "face_detection_yunet_2023mar.onnx"
    if not model.exists() or not hasattr(cv2, "FaceDetectorYN"):
        return None
    cap = cv2.VideoCapture(str(video))
    W0, H0 = cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
    if not W0:
        return None
    import shutil
    import tempfile
    ascii_model = Path(tempfile.gettempdir()) / model.name      # OpenCV can't open paths with Cyrillic
    if not ascii_model.exists():
        shutil.copy2(model, ascii_model)
    det = cv2.FaceDetectorYN.create(str(ascii_model), "", (int(W0), int(H0)), 0.8, 0.3, 50)
    hits, grays = [], []
    n = 8
    for i in range(n):
        cap.set(cv2.CAP_PROP_POS_MSEC, (0.5 + i) / n * length * 1000)
        ok, fr = cap.read()
        if not ok:
            continue
        grays.append(cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY))
        _, faces = det.detect(fr)
        for f in (faces if faces is not None else []):
            x, y, w, h = [int(v) for v in f[:4]]
            if not (H0 * 0.04 < h < H0 * 0.35):
                continue
            cx, cy = (x + w / 2) / W0, (y + h / 2) / H0
            if cx < 0.33 or cx > 0.67 or cy < 0.33 or cy > 0.67:   # cams live near edges/corners, not dead centre
                hits.append((x, y, w, h))
    cap.release()
    if len(hits) < 4:
        return None
    # largest cluster of boxes at (almost) the same place
    best = []
    for h0 in hits:
        grp = [h for h in hits if abs(h[0] - h0[0]) < W0 * 0.04 and abs(h[1] - h0[1]) < H0 * 0.04]
        if len(grp) > len(best):
            best = grp
    if len(best) < 4:
        return None
    x = sorted(b[0] for b in best)[len(best) // 2]
    y = sorted(b[1] for b in best)[len(best) // 2]
    s = sorted(b[2] for b in best)[len(best) // 2]
    fh = sorted(b[3] for b in best)[len(best) // 2]
    W0, H0 = int(W0), int(H0)
    box = _cam_edges(grays, x, y, s, fh, W0, H0)
    if box is None:                               # no clear overlay border: generous box around the face
        cw, ch = s * 5.0, s * 3.8
        cx, cy = x + s / 2, y + fh * 0.7
        x0 = max(0, min(W0 - cw, cx - cw / 2))
        y0 = max(0, min(H0 - ch, cy - ch / 2))
        box = (x0, y0, min(cw, W0), min(ch, H0))
    x0, y0, cw, ch = box
    return int(x0) // 2 * 2, int(y0) // 2 * 2, int(cw) // 2 * 2, int(ch) // 2 * 2


def _cam_edges(grays, fx, fy, s, fh, W0, H0):
    """Webcam overlays have borders that stay put while the game moves: average edge maps over the sampled
    frames and walk outwards from the face to the first persistent line (or the frame edge)."""
    import cv2
    import numpy as np
    if len(grays) < 4:
        return None
    E = np.mean([cv2.Canny(g, 50, 150) > 0 for g in grays], axis=0)
    r0, r1 = max(0, fy - s // 2), min(H0, fy + fh + s // 2)
    c0, c1 = max(0, fx - s // 2), min(W0, fx + s + s // 2)

    def walk(axis, start, stop, step):
        for p in range(start, stop, step):
            line = E[r0:r1, p] if axis == "x" else E[p, c0:c1]
            if line.size and line.mean() > 0.5:
                return p, True
        return min(max(stop - step, 0), W0 if axis == "x" else H0), stop in (-1, W0, H0)

    left, lf = walk("x", fx - 3, max(-1, fx - 8 * s), -1)
    right, rf = walk("x", fx + s + 3, min(W0, fx + 9 * s), 1)
    top, tf = walk("y", fy - 3, max(-1, fy - 5 * s), -1)
    bot, bf = walk("y", fy + fh + 3, min(H0, fy + fh + 6 * s), 1)
    if not (lf and rf and tf and bf):
        return None
    left, top = max(0, left + 1), max(0, top + 1)
    right, bot = min(W0, right), min(H0, bot)
    cw, ch = right - left, bot - top
    if not (1.6 * s <= cw <= 14 * s and 1.4 * fh <= ch <= 10 * fh and 0.7 <= cw / max(ch, 1) <= 2.6):
        return None
    return left, top, cw, ch


STOP_EDGE = {"to", "is", "the", "a", "an", "and", "of", "that", "for", "in", "on", "with", "but", "so", "or", "it's",
             "i", "you", "we", "my", "your", "this", "be", "have", "do", "if", "at", "as",
             "и", "в", "что", "на", "с", "а", "но", "не", "это", "как", "по", "к", "у", "же", "я", "ты", "мы", "ну"}


def pick_phrase(words, burst_off):
    """A COMPLETE line the streamer said right before chat exploded. Fragments ("have to do is") are rejected:
    then the caller uses a hook title instead."""
    ws = [w for w in words if burst_off - 10 <= w["s"] <= burst_off + 1.5]
    phrases, cur = [], []
    for w in ws:
        if cur and (w["s"] - cur[-1]["e"] > 0.45 or cur[-1]["w"][-1:] in ".!?…"):
            phrases.append(cur)
            cur = []
        cur.append(w)
    if cur:
        phrases.append(cur)

    def score(p):
        ws_ = [x["w"].lower().strip(".,!?…\"'") for x in p]
        if not (3 <= len(p) <= 8) or ws_[0] in STOP_EDGE and len(p) < 4 or ws_[-1] in STOP_EDGE:
            return -1
        end = p[-1]["w"][-1:]
        sc = 2.0 if end in "!?" else 1.0 if end in "." else 0.2
        sc += 0.8 if any(len(x) >= 5 for x in ws_) else 0
        sc += 0.6 if p is phrases[-1] or p is phrases[-2:][0] else 0
        return sc

    good = [(score(p), p) for p in phrases]
    good = [g for g in good if g[0] >= 1.6]
    if not good:
        return None
    p = max(good, key=lambda g: g[0])[1]
    txt = mask(" ".join(x["w"] for x in p)).strip(" ,…-")
    return txt if len(txt) >= 8 else None


def overlay_cam(path, title, credit, seam):
    title = no_emoji(title)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle([0, seam - 4, W, seam + 4], fill=(255, 255, 255, 255))
    f = font(F_HEAD, 78 if len(title) < 30 else 64)
    lines, cur = 1, ""
    for word in title.upper().split():
        trial = (cur + " " + word).strip()
        if d.textlength(trial, font=f) > W - 120 and cur:
            lines, cur = lines + 1, word
        else:
            cur = trial
    block = lines * (f.size + 8)
    y = seam - block // 2
    d.rounded_rectangle([40, y - 18, W - 40, y + block + 10], radius=26, fill=(10, 6, 20, 215))
    text_block(d, title.upper(), f, W - 120, y, stroke=3)
    pill(d, 0, H - 250, credit, font(F_UI, 38), PINK + (235,), fg=(255, 255, 255), center=True)
    img.save(path)


BANNER_Y = 1470          # banner zone: under subtitles, above the streamer credit, outside TikTok/Shorts UI


def add_banner(overlay_path, banner):
    """banner = {"image": "path.png"} or {"text": "..."}; image wins if the file exists. Drawn into the overlay PNG."""
    if not banner:
        return
    img = Image.open(overlay_path).convert("RGBA")
    src = banner.get("image")
    path = (Path(__file__).resolve().parent.parent / src) if src else None
    if path and path.exists():
        b = Image.open(path).convert("RGBA")
        k = min(940 / b.width, 170 / b.height, 1.0 if b.width <= 940 and b.height <= 170 else 99)
        b = b.resize((max(1, int(b.width * k)), max(1, int(b.height * k))))
        img.alpha_composite(b, ((W - b.width) // 2, BANNER_Y + (170 - b.height) // 2))
    elif banner.get("text"):
        d = ImageDraw.Draw(img)
        f = font(F_UI, 44)
        txt = banner["text"]
        while d.textlength(txt, font=f) > 900 and f.size > 26:
            f = font(F_UI, f.size - 2)
        tw = d.textlength(txt, font=f)
        x0, y0 = (W - tw) / 2 - 34, BANNER_Y + 40
        d.rounded_rectangle([x0, y0, x0 + tw + 68, y0 + f.size + 36], radius=(f.size + 36) // 2,
                            fill=tuple(banner.get("bg", (255, 214, 0))) + (240,))
        d.text((x0 + 34, y0 + 18 - f.size * 0.1), txt, font=f, fill=tuple(banner.get("fg", (10, 6, 20))))
    img.save(overlay_path)


KEY = "0x13FF08"          # green of the sponsor's chroma-key files


def ad_label_png(path, text):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = font(F_UI, 30)
    tw = d.textlength(text, font=f)
    d.rounded_rectangle([W - tw - 70, 40, W - 30, 40 + f.size + 22], radius=20, fill=(0, 0, 0, 170))
    d.text((W - tw - 50, 50), text, font=f, fill=(255, 255, 255))
    img.save(path)


def ad_schedule(ads, length, burst_off):
    """Sponsor slots that never cover the moment chat reacted to (burst_off-6 .. burst_off+3)."""
    if not ads:
        return []
    hot = (burst_off - 6, burst_off + 3) if burst_off is not None else (length * 0.6, length * 0.75)
    free = lambda a, b: b <= hot[0] or a >= hot[1]
    out = []
    st, sd = ads.get("sticker"), float(ads.get("sticker_sec", 12.25))
    md, mdd = ads.get("midroll"), float(ads.get("midroll_sec", 3.2))
    if st and length >= 2 + sd:
        out.append(("sticker", st, 1.5))
    if md:
        for t in (hot[0] - mdd - 1.0, 1.5 + sd + 0.5, hot[1] + 1.0):
            if t >= 1.0 and t + mdd <= length - 0.5 and free(t, t + mdd) and not any(
                    a < t + mdd and t < a + (sd if k == "sticker" else mdd) for k, _, a in out):
                out.append(("midroll", md, round(t, 2)))
                break
    if st and ads.get("sticker_twice", True):     # second sticker pass after the moment if it fits whole
        t = hot[1] + 0.5
        if t + sd <= length - 0.3 and not any(a < t + sd and t < a + (sd if k == "sticker" else mdd) for k, _, a in out):
            out.append(("sticker", st, round(t, 2)))
    return out


def render_final(raw, ov, fc, out, ads, length, burst_off, cam_h, out_dir):
    enc = ["-c:v", "h264_nvenc", "-preset", "p5", "-cq", "19", "-maxrate", "12M", "-bufsize", "24M", "-r", "30", "-c:a", "aac", "-b:a", "160k",
           "-movflags", "+faststart", str(out)]
    slots = ad_schedule(ads, length, burst_off)
    root_ = Path(__file__).resolve().parent.parent
    music = (ads or {}).get("music")
    music = root_ / music if music and (root_ / music).exists() else None
    if music and not slots:            # music-campaign track under the clip (paid per view by the artist)
        vol = (ads or {}).get("music_volume", 0.22)
        sh(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(raw), "-i", str(ov), "-stream_loop", "-1",
            "-i", str(music), "-filter_complex", fc + f";[2:a]aresample=48000,volume={vol}[m];[0:a]aresample=48000[a0];"
            "[a0][m]amix=inputs=2:normalize=0:duration=first,loudnorm=I=-14:TP=-1.5:LRA=11[a]",
            "-map", "[v]", "-map", "[a]", "-t", f"{length:.2f}"] + enc)
        return [("music", str(music), 0)]
    if not slots:
        sh(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(raw), "-i", str(ov), "-filter_complex", fc,
            "-map", "[v]", "-map", "0:a", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11"] + enc)
        return []
    root = Path(__file__).resolve().parent.parent
    inputs = ["-i", str(raw), "-i", str(ov)]
    g = [fc.replace("[v]", "[v0]")]
    cur, n, amix, enables = "v0", 2, [], []
    sx = W - 600
    sy = (cam_h + 110) if cam_h else VID_Y + 300
    sw_ = 580 if cam_h else 420
    if not cam_h:
        sx = 10
    for i, (kind, f, t) in enumerate(slots):
        inputs += ["-i", str(root / f)]
        if kind == "sticker":
            g.append(f"[{n}:v]crop=1500:1150:270:390,chromakey={KEY}:0.17:0.06,despill=type=green,scale={sw_}:-2,"
                     f"setpts=PTS-STARTPTS+{t}/TB[ad{i}]")
            g.append(f"[{cur}][ad{i}]overlay={sx}:{sy}:eof_action=pass[v{i + 1}]")
            enables.append(f"between(t,{t},{t + float(ads.get('sticker_sec', 12.25))})")
        else:
            g.append(f"[{n}:v]chromakey={KEY}:0.17:0.06,despill=type=green,scale=1080:1920,"
                     f"setpts=PTS-STARTPTS+{t}/TB[ad{i}]")
            g.append(f"[{cur}][ad{i}]overlay=0:0:eof_action=pass[v{i + 1}]")
            ms = int(t * 1000)
            g.append(f"[{n}:a]aresample=48000,adelay={ms}|{ms},volume={ads.get('midroll_volume', 0.9)}[aa{i}]")
            amix.append(f"[aa{i}]")
            enables.append(f"between(t,{t},{t + float(ads.get('midroll_sec', 3.2))})")
        cur, n = f"v{i + 1}", n + 1
    label = ads.get("label", "Реклама") + (f" · erid: {ads['erid']}" if ads.get("erid") else "")
    lp = Path(out_dir) / "adlabel.png"
    ad_label_png(lp, label)
    inputs += ["-loop", "1", "-i", str(lp)]
    g.append(f"[{cur}][{n}:v]overlay=0:0:shortest=1:enable='{'+'.join(enables)}'[v]")
    a_in = "[0:a]aresample=48000" + ("[a0];[a0]" + "".join(amix) + f"amix=inputs={len(amix) + 1}:normalize=0:duration=first,"
                                       if amix else ",")
    g.append(a_in + "loudnorm=I=-14:TP=-1.5:LRA=11[a]")
    sh(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"] + inputs +
       ["-filter_complex", ";".join(g), "-map", "[v]", "-map", "[a]", "-t", f"{length:.2f}"] + enc)
    return slots




def add_teaser(path, peak, dur=1.6):
    """Hook: open on the climax (the streamer's peak reaction) for 1.6 s, flash to white, then play the story.
    Viewers stay to see HOW it got there; the weak 'nothing happens yet' first seconds are gone."""
    path = Path(path)
    tmp = path.with_name("teaser_tmp.mp4")
    a, b = max(0.0, peak - 0.2), peak - 0.2 + dur
    fc = (f"[0:v]split[v0][v1];[0:a]asplit[a0][a1];"
          f"[v0]trim=start={a:.2f}:end={b:.2f},setpts=PTS-STARTPTS,fade=t=out:st={dur - 0.14:.2f}:d=0.14:color=white[tv];"
          f"[a0]atrim=start={a:.2f}:end={b:.2f},asetpts=PTS-STARTPTS,afade=t=out:st={dur - 0.15:.2f}:d=0.15[ta];"
          f"[v1]setpts=PTS-STARTPTS,fade=t=in:st=0:d=0.12:color=white[mv];[a1]asetpts=PTS-STARTPTS[ma];"
          f"[tv][ta][mv][ma]concat=n=2:v=1:a=1[v][a]")
    sh(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(path), "-filter_complex", fc, "-map", "[v]",
        "-map", "[a]", "-c:v", "h264_nvenc", "-preset", "p6", "-cq", "19", "-maxrate", "12M", "-bufsize", "24M",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(tmp)])
    tmp.replace(path)


def loopify(path, fade=0.45):
    """TikTok loop trick: the last ~0.45 s dissolves into the opening frames, so the replay feels continuous."""
    path = Path(path)
    d = float(sh(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)]).strip() or 0)
    if d < 6:
        return
    tmp = path.with_name("loop_tmp.mp4")
    st = d - fade
    fc = (f"[0:v]split[a][b];[b]trim=0:{fade},setpts=PTS-STARTPTS+{st:.3f}/TB,format=yuva420p,"
          f"fade=in:st={st:.3f}:d={fade}:alpha=1[h];[a][h]overlay=eof_action=pass,format=yuv420p[v];"
          f"[0:a]afade=t=out:st={st:.3f}:d={fade}[a]")
    sh(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(path), "-filter_complex", fc, "-map", "[v]",
        "-map", "[a]", "-c:v", "h264_nvenc", "-preset", "p5", "-cq", "19", "-maxrate", "12M", "-bufsize", "24M",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(tmp)])
    tmp.replace(path)

def make_clip(segs, offset, length, out_dir, title, credit, category="", whisper_model="small", burst_off=None,
              title_fn=None, lang="ru", banner=None, ads=None, react_cut=True, slot=None):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    lst = out_dir / "segs.txt"
    lst.write_text("".join(f"file '{Path(p).resolve().as_posix()}'\n" for p in segs), encoding="utf-8")
    raw = out_dir / "raw.mp4"
    sh(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
        "-ss", f"{offset:.2f}", "-t", f"{length:.2f}", "-map", "0:v:0", "-map", "0:a:0",
        "-c:v", "h264_nvenc", "-preset", "p5", "-cq", "20", "-c:a", "aac", "-b:a", "160k", str(raw)])
    wav = out_dir / "a.wav"
    sh(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(raw), "-ac", "1", "-ar", "16000", str(wav)])
    words = transcribe(wav, whisper_model, lang)
    (out_dir / "words.json").write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")
    ass = out_dir / "caps.ass"
    ass_from_words(words, ass)
    phrase = pick_phrase(words, burst_off) if burst_off is not None else None
    if title_fn:
        title = title_fn(phrase) or title
    ov = out_dir / "overlay.png"
    out = out_dir / "clip.mp4"
    assp = ass.as_posix().replace(":", "\\:")
    cam = detect_facecam(raw, length)
    try:
        from clipper import emotion as _emo
        emo = _emo.analyze(raw, cam, length, burst_off, " ".join(w["w"] for w in words))
    except Exception:
        emo = {"score": None, "peak_t": max(1.0, (burst_off if burst_off is not None else length * 0.6) - 1.2)}
    if cam:                                           # чистый стиль по примеру владельца (A/B на Dota)
        try:
            from clipper import clean
            if clean.wanted(credit, out_dir) and clean.compose(raw, words, cam, length, credit, out, out_dir, lang):
                cover = out_dir / "cover.jpg"
                sh(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", "1", "-i", str(out), "-frames:v", "1", "-q:v", "3", str(cover)])
                real = float(sh(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)]).strip() or 1)
                for tmp in (wav, lst):
                    tmp.unlink(missing_ok=True)
                return {"file": out, "cover": cover, "raw": raw, "transcript": " ".join(w["w"] for w in words), "words": len(words),
                        "title": title, "layout": "cam", "cam": cam, "real": real, "emotion": emo, "authorship": False}
        except Exception as e:
            print("clean style failed, using classic:", str(e)[:200], flush=True)
    try:                                              # без вебки clean не работает, и клип выходил целиком по 60 с: режем до сути здесь
        from clipper import clean
        if length > 33 and not clean.is_dota(credit.rstrip("/").split("/")[-1]):
            p = clean.plan(words, length, credit.rstrip("/").split("/")[-1], lang)
            a, b = p["a"], p["b"]
            if 12 <= b - a < length - 3:
                cut = out_dir / "cut_tmp.mp4"
                sh(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{a:.2f}", "-i", str(raw), "-t", f"{b - a:.2f}",
                    "-c:v", "h264_nvenc", "-preset", "p5", "-cq", "19", "-c:a", "aac", "-b:a", "192k", str(cut)])
                cut.replace(raw)
                words = [{**w, "s": max(0.0, w["s"] - a), "e": w["e"] - a} for w in words if w["s"] >= a - 0.05 and w["e"] <= b + 0.3]
                (out_dir / "words.json").write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")
                length = b - a
                burst_off = burst_off - a if burst_off is not None and 0 <= burst_off - a <= length else None
                emo = {**emo, "peak_t": min(max(1.0, emo["peak_t"] - a), max(1.0, length - 2))}
                ass_from_words(words, ass)
    except Exception as e:
        print("trim failed, keeping full length:", str(e)[:200], flush=True)
    rs = emo["peak_t"]
    react = f"between(t,{rs:.2f},{rs + 1.6:.2f})" if react_cut else "0"
    # second punch-in on the other big moment (chat explosion) if it is far enough from the voice peak
    t2 = (burst_off - 0.4) if (react_cut and burst_off is not None and abs(burst_off - 0.4 - rs) > 3
                              and 1.0 < burst_off < length - 1.5) else None
    react2 = f"between(t,{t2:.2f},{t2 + 1.0:.2f})" if t2 is not None else "0"
    style = random.choice(["bw", "shake", "flash"])
    look = {"bw": "hue=s=0,eq=contrast=1.2:brightness=-0.03",
            "shake": "eq=contrast=1.12:saturation=1.25",
            "flash": f"eq=eval=frame:contrast=1.15:brightness='0.45*max(0,1-(t-{rs:.2f})*5)'"}[style]
    shake = "crop=iw*0.9:ih*0.9:(iw-ow)/2+14*sin(t*47):(ih-oh)/2+14*cos(t*39)"
    if cam:   # streamer format: webcam on top, zoomed gameplay below
        sw, sh_ = [int(v) for v in sh(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                       "stream=width,height", "-of", "csv=p=0", str(raw)]).strip().split(",")[:2]]
        cx, cy, cw, ch = cam
        cam_h = max(480, min(760, int(1080 * ch / cw) // 2 * 2))
        game_h = H - cam_h
        gw = min(sw, int(sh_ * 1080 / game_h) // 2 * 2)
        overlay_cam(ov, title, credit, cam_h)
        add_banner(ov, banner)
        fc = (f"[0:v]split=4[a][b][c][d];[a]crop={cw}:{ch}:{cx}:{cy},scale=1080:{cam_h}:flags=lanczos,unsharp=5:5:0.6[cam];"
              f"[b]crop={gw}:{sh_}:{(sw - gw) // 2}:0,scale=1080:{game_h}:flags=lanczos,unsharp=5:5:0.5[game];[cam][game]vstack[v1];"
              f"[v1][1:v]overlay=0:0,subtitles='{assp}'[v2];"
              f"[c]crop={cw}:{ch}:{cx}:{cy},scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,"
              f"crop=1080:1920,{shake + ',scale=1080:1920,' if style == 'shake' else ''}{look},unsharp=5:5:0.8[rc];"
              f"[d]crop={int(cw * 0.7)}:{int(ch * 0.7)}:{cx + int(cw * 0.15)}:{cy + int(ch * 0.1)},"
              f"scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920,{shake},scale=1080:1920,"
              f"eq=contrast=1.1:saturation=1.3[rc2];"
              f"[v2][rc]overlay=0:0:enable='{react}'[v3];[v3][rc2]overlay=0:0:enable='{react2}'[v]")
    else:     # no cam found: whole frame in the middle over a blurred copy
        overlay_png(ov, title, credit, category)
        add_banner(ov, banner)
        fc = (f"[0:v]split=3[a][b][c];[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
              f"boxblur=24:2,eq=brightness=-0.18:saturation=1.2[bg];[b]scale=-2:{FG_H}:flags=lanczos,crop=1080:{FG_H},unsharp=5:5:0.5[fg];"
              f"[bg][fg]overlay=0:{VID_Y}[v1];[v1][1:v]overlay=0:0,subtitles='{assp}'[v2];"
              f"[c]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
              f"{shake + ',scale=1080:1920,' if style == 'shake' else ''}{look}[rc];"
              f"[v2][rc]overlay=0:0:enable='{react}'[v]")
    render_final(raw, ov, fc, out, ads, length, burst_off, (cam_h if cam else None), out_dir)
    teased = False
    if rs > 5:
        try:
            add_teaser(out, rs)
            teased = True
        except Exception:
            pass
    beats = None
    if slot:   # authorship layer (config "originality", default OFF); never raises, clip unchanged on any failure
        try:
            from clipper import authorship as _au
            beats = _au.maybe_apply(out, words, credit.split("/")[-1], slot, lang, out_dir,
                                    shift=1.6 if teased else 0.0, peak_t=rs + (1.6 if teased else 0.0))
        except Exception:
            beats = None
    if not beats:   # the verdict end-card replaces the seamless loop
        try:
            loopify(out)
        except Exception:
            pass
    cover = out_dir / "cover.jpg"
    real = float(sh(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)]).strip() or 1)
    sh(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{max(0.0, min(length * 0.45, real - 0.6)):.2f}", "-i", str(out),
        "-frames:v", "1", "-q:v", "3", str(cover)])
    for tmp in (wav, lst):
        tmp.unlink(missing_ok=True)
    return {"file": out, "cover": cover, "raw": raw, "transcript": " ".join(w["w"] for w in words), "words": len(words),
            "title": title, "layout": "cam" if cam else "full", "cam": cam, "real": real, "emotion": emo,
            "authorship": bool(beats)}
