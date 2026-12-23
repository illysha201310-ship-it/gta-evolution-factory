"""Authorship layer (docs/ORIGINALITY_LAYER_PROPOSAL.md): the channel's own visible contribution on a finished clip.

  1. context card   - first 1.2 s, <= 9 words: what is happening / what is at stake (not visible on screen)
  2. 2-3 commentary lines from the channel's voice, at timestamps chosen by the LLM
  3. verdict end-card - last 1.8 s, <= 7 words: why it is funny / impressive
  + per-channel colour/label table (series identity).

Text comes ONLY from the LLM (company.runtimes.run_claude_cli). No LLM -> None -> clip stays unchanged
(template text is exactly what YouTube does not count as a contribution).

Safety: every public entry point (maybe_apply, apply_to_clip) swallows all exceptions and leaves the clip untouched.
Default OFF: config.json -> "originality": {"enabled": false, "slots": []}.

CLI (dry run on finished clips, never writes into the source folder):
    python -m clipper.authorship remake media/clips/01438_yourragegaming --slot us3 --out ВЫЛОЖИТЬ_ТЕСТ_СЛОЙ
"""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

NOWIN = 0x08000000 if sys.platform == "win32" else 0
LOW = 0x00004000 if sys.platform == "win32" else 0      # BELOW_NORMAL priority: never slow the live factory
W, H = 1080, 1920
CTX_END = 1.2
VERDICT_SEC = 1.8
NOTE_SEC = 1.9
NOTE_Y = 1120          # above the ASS subtitles (Alignment 8, MarginV 1290)

# slot -> voice of the channel (who is speaking on screen)
VOICE = {
    "ru2":   "ироничный ведущий рубрики «Приколы GTA 6»: коротко, по-дружески, подкалывает",
    "dota1": "дотер с 6k: объясняет, почему момент гениальный или позорный, сленг умеренный",
    "us3":   "GTA 6 detail hunter: explains the hidden detail or what this moment reveals about the game",
    "en2":   "chat-energy narrator: one-line verdicts, rates how hard chat exploded",
    "us2":   "Vice City Daily host: news angle, what this means for GTA 6",
    "en":    "ведущий «Чат в шоке»: что произошло и почему чат взорвался",
}
DEFAULT_VOICE = "sharp shorts commentator with a clear opinion"

# slot -> colours (RGB) and the label shown on cards (series identity)
BRAND = {
    "ru2":   {"bg": (255, 214, 0),  "fg": (20, 20, 20),    "accent": (225, 30, 100), "label": "ПРИКОЛЫ GTA 6"},
    "dota1": {"bg": (180, 0, 20),   "fg": (255, 255, 255), "accent": (255, 210, 0),  "label": "ZXC РАЗБОР"},
    "us3":   {"bg": (10, 200, 190), "fg": (5, 10, 20),     "accent": (200, 20, 120), "label": "UNSEEN DETAIL"},
    "en2":   {"bg": (130, 60, 255), "fg": (255, 255, 255), "accent": (255, 230, 0),  "label": "CHAT METER"},
    "us2":   {"bg": (255, 110, 40), "fg": (255, 255, 255), "accent": (20, 20, 20),   "label": "VICE CITY DAILY"},
    "en":    {"bg": (0, 170, 255),  "fg": (255, 255, 255), "accent": (255, 220, 0),  "label": "ЧАТ В ШОКЕ"},
}
DEFAULT_BRAND = {"bg": (30, 30, 40), "fg": (255, 255, 255), "accent": (255, 200, 0), "label": ""}

LABELS = {"ru": {"context": "КОНТЕКСТ", "verdict": "ВЕРДИКТ"}, "en": {"context": "CONTEXT", "verdict": "VERDICT"}}


# ---------------------------------------------------------------- config
def config():
    """originality block from clipper/config.json; any problem -> OFF."""
    try:
        c = json.loads((ROOT / "clipper" / "config.json").read_text(encoding="utf-8"))
        o = c.get("originality") or {}
        return {"enabled": bool(o.get("enabled")), "slots": list(o.get("slots") or [])}
    except Exception:
        return {"enabled": False, "slots": []}


def enabled_for(slot):
    o = config()
    return bool(slot) and o["enabled"] and slot in o["slots"]


# ---------------------------------------------------------------- script (LLM)
def _no_emoji(t):
    try:
        from clipper.editor import no_emoji
        t = no_emoji(t)
    except Exception:
        t = re.sub(r"[\U0001F000-\U0001FFFF☀-➿️‍]", "", t or "")
    return re.sub(r"[#\"«»“”]", "", t).strip()


def _cap_words(t, n):
    return " ".join(_no_emoji(t).split()[:n]).rstrip(",;:-")


def _timed(words, limit=1800):
    s = " ".join(f"[{w['s']:.1f}]{w['w']}" for w in words if isinstance(w, dict) and "s" in w and "w" in w)
    return s[:limit]


def make_script(words, streamer, slot, lang, length, shift=0.0, peak_t=None, timeout=120):
    """LLM -> {context, notes:[{t, text}], verdict}; timestamps on the FINAL video timeline (words + shift).
    None when the LLM is unavailable or the answer fails validation."""
    lang = "ru" if (lang or "ru").startswith("ru") else "en"
    if not words:
        return None
    from company import runtimes
    voice = VOICE.get(slot, DEFAULT_VOICE)
    span = (1.6, max(2.0, length - shift - VERDICT_SEC - NOTE_SEC - 0.2))
    prompt = (
        "You are the on-screen voice of a YouTube Shorts channel that comments on Twitch clips.\n"
        f"Persona: {voice}. Write in {'Russian' if lang == 'ru' else 'English'}.\n"
        f"Clip: streamer {streamer}, length {length - shift:.1f}s"
        + (f", climax at {peak_t - shift:.1f}s" if peak_t is not None else "") + ".\n"
        f"What the streamer says (timestamped words, seconds): {_timed(words)}\n\n"
        "Return ONLY JSON, no prose:\n"
        '{"context": "max 9 words: what is going on / what is at stake BEFORE we see it. Starts with a fact, not a hype word",\n'
        ' "notes": [{"t": seconds, "text": "max 6 words: YOUR own remark, adds info or opinion, never repeats the subtitles"}],\n'
        ' "verdict": "max 7 words: why this is funny or impressive"}\n'
        f"Rules: exactly 2 or 3 notes, each t between {span[0]:.1f} and {span[1]:.1f} and at least 2.5s apart; "
        "do not invent events that are not in the transcript; no slurs, no swearing, no emoji, no hashtags."
    )
    r = runtimes.run_claude_cli(prompt, tier="fast", timeout=timeout)
    if not getattr(r, "ok", False) or not r.text:
        return None
    m = re.search(r"\{.*\}", r.text, re.S)
    try:
        d = json.loads(m.group(0)) if m else None
    except ValueError:
        return None
    return validate(d, length, shift, peak_t)


def validate(d, length, shift=0.0, peak_t=None):
    """Hard limits: word counts, timings inside the clip, no overlap with context/verdict/each other/climax."""
    if not isinstance(d, dict):
        return None
    ctx, ver = _cap_words(str(d.get("context") or ""), 9), _cap_words(str(d.get("verdict") or ""), 7)
    if len(ctx.split()) < 2 or len(ver.split()) < 2:
        return None
    notes, last = [], -9.0
    def _t(n):
        try:
            return float(n.get("t"))
        except (TypeError, ValueError):
            return 0.0
    for n in sorted((n for n in (d.get("notes") or []) if isinstance(n, dict)), key=_t):
        try:
            t = float(n["t"]) + shift
        except (KeyError, TypeError, ValueError):
            continue
        txt = _cap_words(str(n.get("text") or ""), 6)
        if not txt or t < CTX_END + 0.4 or t + NOTE_SEC > length - VERDICT_SEC - 0.1 or t - last < NOTE_SEC + 0.3:
            continue
        if peak_t is not None and abs(t - peak_t) < 0.8:
            continue
        notes.append({"t": round(t, 2), "text": txt})
        last = t
        if len(notes) == 3:
            break
    if len(notes) < 2:
        return None
    return {"context": ctx, "notes": notes, "verdict": ver}


# ---------------------------------------------------------------- cards (PIL)
def _font(path, size):
    from factory.graphics import font
    return font(path, size)


def _wrap(d, text, f, box_w):
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) > box_w and cur:
            lines.append(cur)
            cur = w
        else:
            cur = t
    if cur:
        lines.append(cur)
    return lines


def card_png(path, text, brand, lang, kind):
    """Full-frame transparent PNG: brand plate at the top (context) or centre (verdict)."""
    from PIL import Image, ImageDraw
    from factory.graphics import F_HEAD, F_UI
    text = _no_emoji(text).upper()
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = _font(F_HEAD, 78 if len(text) < 34 else 66)
    lines = _wrap(d, text, f, W - 200)[:4]
    lab = LABELS[lang][kind] + (f"  ·  {brand['label']}" if brand.get("label") else "")
    fl = _font(F_UI, 36)
    h = 30 + 50 + len(lines) * (f.size + 10) + 30
    y0 = 250 if kind == "context" else (H - h) // 2
    d.rounded_rectangle((60, y0 + 8, W - 60, y0 + h + 8), radius=36, fill=(0, 0, 0, 120))      # soft shadow
    d.rounded_rectangle((60, y0, W - 60, y0 + h), radius=36, fill=brand["bg"] + (240,))
    d.rounded_rectangle((60, y0, 74, y0 + h), radius=7, fill=brand["accent"] + (255,))
    d.text((100, y0 + 30), _no_emoji(lab), font=fl, fill=brand["accent"] + (255,))
    y = y0 + 30 + 50
    for ln in lines:
        tw = d.textlength(ln, font=f)
        d.text(((W - tw) / 2, y), ln, font=f, fill=brand["fg"] + (255,))
        y += f.size + 10
    img.save(path)


def note_png(path, text, brand):
    """Narrow 'channel remark' plate on the left, above the subtitles."""
    from PIL import Image, ImageDraw
    from factory.graphics import F_UI
    text = _no_emoji(text)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = _font(F_UI, 48)
    while d.textlength(text, font=f) > W - 200 and f.size > 30:
        f = _font(F_UI, f.size - 4)
    tw = int(d.textlength(text, font=f))
    y = NOTE_Y
    d.rounded_rectangle((40, y, 40 + tw + 90, y + f.size + 44), radius=26, fill=brand["bg"] + (235,))
    d.rounded_rectangle((40, y, 56, y + f.size + 44), radius=8, fill=brand["accent"] + (255,))
    d.text((80, y + 18), text, font=f, fill=brand["fg"] + (255,))
    img.save(path)


# ---------------------------------------------------------------- ffmpeg
def _run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=NOWIN | LOW)
    if p.returncode:
        raise RuntimeError(p.stderr[-600:])
    return p.stdout


def duration(path):
    return float(_run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)]).strip())


def render(src, dst, sheet, brand, lang, work):
    """Composite cards on src -> dst (src is never modified). One re-encode, nvenc, libx264 fallback."""
    src, dst, work = Path(src), Path(dst), Path(work)
    work.mkdir(parents=True, exist_ok=True)
    dur = duration(src)
    ctx, ver = work / "a_ctx.png", work / "a_ver.png"
    card_png(ctx, sheet["context"], brand, lang, "context")
    card_png(ver, sheet["verdict"], brand, lang, "verdict")
    inputs = ["-i", str(src)]
    img = lambda p: ["-loop", "1", "-framerate", "30", "-t", f"{dur:.2f}", "-i", str(p)]
    inputs += img(ctx) + img(ver)
    vs = dur - VERDICT_SEC
    g = ["[0:v]setpts=PTS-STARTPTS[b0]",
         f"[1:v]format=rgba,fade=t=in:st=0:d=0.12:alpha=1,fade=t=out:st={CTX_END - 0.15:.2f}:d=0.15:alpha=1[c]",
         f"[b0][c]overlay=0:0:eof_action=pass:enable='between(t,0,{CTX_END})'[b1]",
         f"[2:v]format=rgba,fade=t=in:st={vs:.2f}:d=0.18:alpha=1[vr]",
         f"[b1][vr]overlay=0:0:eof_action=pass:enable='gte(t,{vs:.2f})'[b2]"]
    cur, k = "b2", 3
    for i, nt in enumerate(sheet["notes"]):
        p = work / f"a_note{i}.png"
        note_png(p, nt["text"], brand)
        inputs += img(p)
        t0, t1 = nt["t"], nt["t"] + NOTE_SEC
        g.append(f"[{k}:v]format=rgba,fade=t=in:st={t0:.2f}:d=0.12:alpha=1,fade=t=out:st={t1 - 0.15:.2f}:d=0.15:alpha=1[n{i}]")
        g.append(f"[{cur}][n{i}]overlay=0:0:eof_action=pass:enable='between(t,{t0:.2f},{t1:.2f})'[m{i}]")
        cur, k = f"m{i}", k + 1
    g.append(f"[{cur}]format=yuv420p[v]")
    base = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-filter_threads", "2", "-filter_complex_threads", "2"]
    tail = ["-filter_complex", ";".join(g), "-map", "[v]", "-map", "0:a?", "-c:a", "copy", "-r", "30",
            "-t", f"{dur:.2f}", "-movflags", "+faststart", str(dst)]
    try:
        _run(base + inputs + tail[:-1] + ["-c:v", "h264_nvenc", "-preset", "p5", "-cq", "19", "-maxrate", "12M",
                                           "-bufsize", "24M", str(dst)])
        enc = "h264_nvenc"
    except Exception:
        _run(base + inputs + tail[:-1] + ["-c:v", "libx264", "-preset", "medium", "-crf", "19", str(dst)])
        enc = "libx264"
    return enc


# ---------------------------------------------------------------- entry points (never raise)
def maybe_apply(out, words, streamer, slot, lang, out_dir, shift=0.0, peak_t=None):
    """Hook for editor.make_clip. Only when config enables this slot. Replaces `out` in place on success.
    Returns the script dict or None. Any exception -> None, clip unchanged."""
    try:
        if not enabled_for(slot):
            return None
        out, out_dir = Path(out), Path(out_dir)
        length = duration(out)
        sheet = make_script(words, streamer, slot, lang, length, shift, peak_t)
        if not sheet:
            return None
        tmp = out.with_name("auth_tmp.mp4")
        lang2 = "ru" if (lang or "ru").startswith("ru") else "en"
        sheet["encoder"] = render(out, tmp, sheet, BRAND.get(slot, DEFAULT_BRAND), lang2, out_dir / "authorship")
        if duration(tmp) < length - 0.5:
            tmp.unlink(missing_ok=True)
            return None
        tmp.replace(out)
        sheet.update(slot=slot, shift=shift)
        (out_dir / "beats.json").write_text(json.dumps(sheet, ensure_ascii=False, indent=1), encoding="utf-8")
        return sheet
    except Exception:
        try:
            Path(out).with_name("auth_tmp.mp4").unlink(missing_ok=True)
        except Exception:
            pass
        return None


def _guess_lang(words):
    txt = " ".join(w.get("w", "") for w in words if isinstance(w, dict))
    return "ru" if len(re.findall(r"[а-яё]", txt, re.I)) > len(txt) * 0.2 else "en"


def apply_to_clip(folder, slot, dst_dir, streamer=None, lang=None):
    """Dry-run / remake on a FINISHED clip folder (read-only): writes <dst_dir>/<folder>_<slot>.mp4 + beats json.
    The finished clip.mp4 usually already starts with a 1.6 s teaser, so words are shifted by it when raw.mp4 shows that."""
    try:
        folder, dst_dir = Path(folder), Path(dst_dir)
        src = folder / "clip.mp4"
        words = json.loads((folder / "words.json").read_text(encoding="utf-8"))
        streamer = streamer or folder.name.split("_", 1)[-1]
        lang = lang or _guess_lang(words)
        length = duration(src)
        shift = 0.0
        if (folder / "raw.mp4").exists():
            shift = 1.6 if length - duration(folder / "raw.mp4") > 1.2 else 0.0
        elif length - max((w.get("e", 0) for w in words), default=0) > 2.5:
            shift = 1.6
        sheet = make_script(words, streamer, slot, lang, length, shift)
        if not sheet:
            return {"folder": folder.name, "ok": False, "error": "no LLM script"}
        dst_dir.mkdir(parents=True, exist_ok=True)
        dst = dst_dir / f"{folder.name}_{slot}.mp4"
        enc = render(src, dst, sheet, BRAND.get(slot, DEFAULT_BRAND), lang, dst_dir / "_work" / folder.name)
        sheet.update(slot=slot, lang=lang, shift=shift, encoder=enc, source=str(src.relative_to(ROOT)) if src.is_relative_to(ROOT) else str(src))
        (dst_dir / f"{folder.name}_{slot}.beats.json").write_text(json.dumps(sheet, ensure_ascii=False, indent=1), encoding="utf-8")
        return {"folder": folder.name, "ok": True, "file": dst, "sheet": sheet}
    except Exception as e:
        return {"folder": str(folder), "ok": False, "error": str(e)[:300]}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["remake"])
    ap.add_argument("folders", nargs="+")
    ap.add_argument("--slot", default="us3")
    ap.add_argument("--out", default=str(ROOT / "ВЫЛОЖИТЬ_ТЕСТ_СЛОЙ"))
    a = ap.parse_args()
    for fd in a.folders:
        r = apply_to_clip(ROOT / fd if not Path(fd).is_absolute() else fd, a.slot, a.out)
        print(json.dumps({k: (str(v) if isinstance(v, Path) else v) for k, v in r.items()}, ensure_ascii=False))
    work = Path(a.out) / "_work"
    shutil.rmtree(work, ignore_errors=True)
