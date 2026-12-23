"""Video Editor: EDL (JSON) -> finished 1080x1920 short. ffmpeg only, runs offline except TTS.

python -m factory.render path/to/edl.json [out_dir]
"""
import json
import sys
from pathlib import Path

from . import audio, graphics
from .audio import FFMPEG, sh

ROOT = Path(__file__).resolve().parent.parent
FPS = 30
VENC = ["-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p", "-r", str(FPS)]


def _src(p):
    if not p:
        return None
    q = Path(p)
    if not q.is_absolute():
        q = ROOT / q
    return q if q.exists() else None


def render_card(seg, i, d, work):
    bg, fg = graphics.card_layers(work, i, seg.get("kicker", ""), seg.get("headline", ""), seg.get("sub", ""),
                                  seg.get("year", ""), seed=i * 13 + 5, theme=seg.get("theme"))
    out = work / f"seg{i:02d}.mp4"
    flt = (f"[0:v]crop=1080:1920:x='(iw-ow)*t/{d:.2f}':y='(ih-oh)*(1-t/{d:.2f})'[bg];"
           f"[1:v]format=rgba,fade=t=in:st=0.05:d=0.35:alpha=1[fg];"
           f"[bg][fg]overlay=0:0,fade=t=in:st=0:d=0.18:color=white,setsar=1[v]")
    sh([FFMPEG, "-y", "-v", "error", "-loop", "1", "-i", str(bg), "-loop", "1", "-i", str(fg),
        "-filter_complex", flt, "-map", "[v]", "-t", f"{d:.3f}", *VENC, str(out)])
    return out


def _cover(w, h):
    return f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}"


GRADE = "eq=contrast=1.07:saturation=1.18:gamma=0.98,unsharp=5:5:0.6"


def render_compare(seg, i, d, work):
    top, bot = seg["top"], seg["bottom"]
    st, sb = _src(top.get("src")), _src(bot.get("src"))
    if not (st and sb):
        missing = top.get("label") if not st else bot.get("label")
        return render_card({"kicker": "нужна запись", "headline": f"{missing}", "sub": "кадр отсутствует в медиатеке"},
                           i, d, work), [top.get("src") if not st else bot.get("src")]
    ov = graphics.label_overlay(work / f"lab{i}.png", [(top.get("label", "THEN"), 120, graphics.THEN),
                                                       (bot.get("label", "NOW"), 1080, graphics.NOW)])
    out = work / f"seg{i:02d}.mp4"
    flt = (f"[0:v]{_cover(1080, 960)},{GRADE}[a];[1:v]{_cover(1080, 960)},{GRADE}[b];[a][b]vstack[s];"
           f"[s][2:v]overlay=0:0,fade=t=in:st=0:d=0.15:color=white,setsar=1[v]")
    sh([FFMPEG, "-y", "-v", "error", "-stream_loop", "-1", "-ss", str(top.get("in", 0)), "-i", str(st),
        "-stream_loop", "-1", "-ss", str(bot.get("in", 0)), "-i", str(sb), "-loop", "1", "-i", str(ov),
        "-filter_complex", flt, "-map", "[v]", "-t", f"{d:.3f}", "-an", *VENC, str(out)])
    return out, []


def render_image(seg, i, d, work):
    """картинка (вырезка-доказательство) с медленным наездом камеры"""
    s = _src(seg.get("src"))
    if not s:
        return render_card({"kicker": "source", "headline": seg.get("label", ""), "sub": ""}, i, d, work), [seg.get("src")]
    out = work / f"seg{i:02d}.mp4"
    n = max(2, int(d * FPS))
    sh([FFMPEG, "-y", "-v", "error", "-i", str(s), "-frames:v", str(n), "-vf",
        f"scale=2160:-2,zoompan=z='min(zoom+0.0012,1.18)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s=1080x1920:fps={FPS},"
        f"fade=t=in:st=0:d=0.15:color=white,setsar=1", *VENC, str(out)])
    return out, []


def render_clip(seg, i, d, work):
    s = _src(seg.get("src"))
    if not s:
        return render_card({"kicker": "нужна запись", "headline": seg.get("label", "кадр"), "sub": "кадр отсутствует в медиатеке"},
                           i, d, work), [seg.get("src")]
    ov = graphics.label_overlay(work / f"lab{i}.png", [(seg["label"], 1500, graphics.NOW)] if seg.get("label") else [])
    out = work / f"seg{i:02d}.mp4"
    if seg.get("fill"):                        # теории/новости: кадр на весь экран + медленная панорама (динамика)
        flt = (f"[0:v]scale={int(1080 * float(seg.get('zoom', 1)))}:{int(1920 * float(seg.get('zoom', 1)))}:force_original_aspect_ratio=increase,crop=1080:1920:x='(iw-ow)*(0.25+0.5*t/{d:.2f})':y=(ih-oh)/2,{GRADE}[c];"
               f"[c][1:v]overlay=0:0,fade=t=in:st=0:d=0.12:color=white,setsar=1[v]")
    else:
      flt = (f"[0:v]split[x][y];[x]{_cover(1080, 1920)},boxblur=28:2,eq=brightness=-0.12[bg];"
           f"[y]scale=1080:-2,{GRADE}[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2[c];"
           f"[c][1:v]overlay=0:0,fade=t=in:st=0:d=0.15:color=white,setsar=1[v]")
    sh([FFMPEG, "-y", "-v", "error", "-stream_loop", "-1", "-ss", str(seg.get("in", 0)), "-i", str(s),
        "-loop", "1", "-i", str(ov), "-filter_complex", flt, "-map", "[v]", "-t", f"{d:.3f}", "-an", *VENC, str(out)])
    return out, []


def ass_time(t):
    h, rem = divmod(max(0, t), 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def build_captions(all_words, path):
    head = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Impact,96,&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,0,0,0,0,100,100,1,0,1,7,3,5,60,60,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    # 1) glue proper names so they are never split across chunks ("Vice City", "Томми Версетти")
    glued = []
    for w in all_words:
        prev = glued[-1] if glued else None
        is_name = w["word"][:1].isupper() and prev is not None and prev["word"][:1].isupper() \
            and prev["word"][-1:] not in ".,!?:;—" and not prev.get("seg_end") and not prev.get("brk") and len(prev["word"].split()) < 3
        if is_name:
            prev["word"] += " " + w["word"]
            prev["end"] = w["end"]
            prev["seg_end"] = w.get("seg_end")
            prev["brk"] = w.get("brk")
        else:
            glued.append(dict(w))
    # 2) chunk into groups of <=3 units, break on punctuation / segment end
    chunks, cur = [], []
    for w in glued:
        if cur and sum(len(x["word"]) + 1 for x in cur) + len(w["word"]) > 17:  # keep a line inside the frame
            chunks.append(cur)
            cur = []
        cur.append(w)
        if len(cur) == 3 or w["word"][-1:] in ".,!?:;—" or w.get("seg_end") or w.get("brk"):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    lines = []
    MIN_EV = 0.18  # no caption event shorter than this (prevents flicker)
    for ci, ch in enumerate(chunks):
        chunk_end = chunks[ci + 1][0]["start"] if ci + 1 < len(chunks) else ch[-1]["end"] + 0.4
        chunk_end = min(chunk_end, ch[-1]["end"] + 0.6)
        events = []
        for wi, w in enumerate(ch):
            end = ch[wi + 1]["start"] if wi + 1 < len(ch) else chunk_end
            if events and end - w["start"] < MIN_EV:   # too short: keep previous highlight longer
                events[-1][1] = end
                continue
            events.append([w["start"], end, wi])
        clean = lambda s: s.upper().rstrip(".,;:—")  # captions show words, not trailing punctuation
        n_chars = sum(len(x["word"]) + 1 for x in ch)
        size = "" if n_chars <= 14 else "{\\fs82}"
        for st, en, wi in events:
            txt = size + " ".join(("{\\c&H2EE6FF&\\fscx112\\fscy112}" + clean(x["word"]) + "{\\r}" + size) if j == wi
                                  else clean(x["word"]) for j, x in enumerate(ch))
            lines.append([st, en, txt])
    # global pass: no event shorter than MIN_EV anywhere (merge into previous, or stretch)
    fixed = []
    for st, en, txt in lines:
        if en - st < MIN_EV:
            if fixed and st - fixed[-1][1] < 0.05:
                fixed[-1][1] = en
                continue
            en = st + MIN_EV
        fixed.append([st, en, txt])
    lines = [f"Dialogue: 0,{ass_time(st)},{ass_time(en)},Cap,,0,0,0,,{{\\pos(540,1440)}}{txt}" for st, en, txt in fixed]
    Path(path).write_text(head + "\n".join(lines) + "\n", encoding="utf-8")


def render(edl, out_dir):
    out_dir = Path(out_dir)
    work = out_dir / "work"
    work.mkdir(parents=True, exist_ok=True)
    sfx = audio.make_sfx(ROOT / "media" / "sfx")
    seg_files, voice_files, durations, all_words, missing = [], [], [], [], []
    t0 = 0.0
    segments = list(edl["segments"])
    last_voice = (segments[-1].get("voice", "") if segments else "").lower()
    cta_key = (edl.get("cta") or "").lower().split("?")[0][:18]
    cta_already = (last_voice.rstrip().endswith("?") or (cta_key and cta_key in last_voice)
                   or any(k in last_voice for k in ("коммент", "пиши", "comment", "kommentar", "schreib")))
    if edl.get("cta") and not cta_already:
        segments.append({"type": "card", "kicker": {"en": "your take?", "de": "deine meinung?"}.get(edl.get("lang"), "твоё мнение?"), "headline": edl["cta"], "voice": edl["cta"], "min_sec": 2.5})

    # Phase 1: synthesize ALL narration with one voice; if any line fails, switch the whole video
    preferred = edl.get("voice", "ru-RU-DmitryNeural")
    chain = [preferred] + [v for v in audio.FALLBACKS.get(preferred.split("-")[0], []) if v != preferred]
    narration, voice, last_err = None, None, None
    for v in chain:
        try:
            narration = []
            for i, seg in enumerate(segments):
                vtext = seg.get("voice", "").strip()
                if vtext:
                    vf = work / f"voice{i:02d}_{v}.mp3"
                    narration.append((vf,) + audio.tts(vtext, v, vf))
                else:
                    narration.append((None, 0.0, []))
            voice = v
            break
        except RuntimeError as e:
            last_err = e
            print(f"[render] voice {v} failed ({e}); trying next")
    if voice is None:
        raise RuntimeError(f"all TTS voices failed: {last_err}")

    for i, seg in enumerate(segments):
        vf, vd, words = narration[i]
        d = max(vd + 0.22, float(seg.get("min_sec", 1.6)))
        kind = seg.get("type", "card")
        if kind == "card":
            f, miss = render_card(seg, i, d, work), []
        elif kind == "compare":
            f, miss = render_compare(seg, i, d, work)
        elif kind == "image":
            f, miss = render_image(seg, i, d, work)
        else:
            f, miss = render_clip(seg, i, d, work)
        missing += [m for m in miss if m]
        seg_files.append(f)
        voice_files.append(vf)
        durations.append(d)
        seg_words = [{"start": w["start"] + t0 + 0.12, "end": w["end"] + t0 + 0.12, "word": w["word"]} for w in words]
        # TTS word timings may drop punctuation: recover sentence breaks from the script text
        cursor, vt = 0, seg.get("voice", "")
        for w in seg_words:
            k = vt.find(w["word"], cursor)
            if k >= 0:
                cursor = k + len(w["word"])
                nxt = vt[cursor:cursor + 2].strip()[:1]
                if nxt and nxt in ".,!?:;—":
                    w["brk"] = True
        if seg_words:  # never let one caption chunk straddle a cut
            seg_words[-1]["seg_end"] = True
        all_words += seg_words
        t0 += d
    total = t0

    # video concat
    lst = work / "concat.txt"
    lst.write_text("".join(f"file '{p.name}'\n" for p in seg_files), encoding="utf-8")
    sh([FFMPEG, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", "concat.txt", "-c", "copy", "video.mp4"], cwd=work)

    # audio: voice track with per-segment padding, whooshes at cuts, ducked music bed
    inputs, flt, labels = [], [], []
    for i, (vf, d) in enumerate(zip(voice_files, durations)):
        if vf:
            inputs += ["-i", str(vf)]
            flt.append(f"[{len(inputs)//2 - 1}:a]aresample=44100,aformat=channel_layouts=stereo,adelay=120|120,apad,atrim=0:{d:.3f}[v{i}]")
        else:
            inputs += ["-f", "lavfi", "-t", f"{d:.3f}", "-i", "anullsrc=r=44100:cl=stereo"]
            flt.append(f"[{len(inputs)//2 - 1}:a]atrim=0:{d:.3f}[v{i}]")
        labels.append(f"[v{i}]")
    n = len(labels)
    flt.append(f"{''.join(labels)}concat=n={n}:v=0:a=1[voice]")
    bed = audio.make_music_bed(work / "bed.wav", total)
    inputs += ["-i", str(bed)]
    bed_idx = len([x for x in inputs if x == "-i"]) - 1
    cuts = [sum(durations[:k]) for k in range(1, n)]
    wh = []
    for k, c in enumerate(cuts):
        inputs += ["-i", str(sfx["whoosh"])]
        idx = len([x for x in inputs if x == "-i"]) - 1
        ms = max(0, int((c - 0.2) * 1000))
        flt.append(f"[{idx}:a]volume=0.55,adelay={ms}|{ms}[w{k}]")
        wh.append(f"[w{k}]")
    inputs += ["-i", str(sfx["hit"])]
    hit_idx = len([x for x in inputs if x == "-i"]) - 1
    flt.append(f"[{hit_idx}:a]volume=0.8[hit]")
    for k, seg in enumerate(segments):              # nat: настоящий звук кадра (мотор, рация) тихо под голосом
        if seg.get("nat") and seg.get("type") == "clip" and _src(seg.get("src")):
            inputs += ["-ss", str(seg.get("in", 0)), "-t", f"{durations[k]:.3f}", "-i", str(_src(seg["src"]))]
            idx = len([x for x in inputs if x == "-i"]) - 1
            ms = int(sum(durations[:k]) * 1000)
            flt.append(f"[{idx}:a]aresample=44100,aformat=channel_layouts=stereo,volume={float(seg['nat'])},afade=t=in:d=0.08,adelay={ms}|{ms}[n{k}]")
            wh.append(f"[n{k}]")
    flt.append("[voice]asplit=2[vo][sc]")
    flt.append(f"[{bed_idx}:a]volume=0.32[bedv];[bedv][sc]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=350[duck]")
    flt.append(f"[vo][duck][hit]{''.join(wh)}amix=inputs={3 + len(wh)}:normalize=0:duration=first,"
               f"loudnorm=I=-14:TP=-1.5:LRA=11,atrim=0:{total:.3f}[aout]")
    sh([FFMPEG, "-y", "-v", "error", *inputs, "-filter_complex", ";".join(flt), "-map", "[aout]",
        "-c:a", "pcm_s16le", "-ar", "44100", str(work / "audio.wav")])

    # captions + brand bug + progress bar, final mux
    build_captions(all_words, work / "captions.ass")
    graphics.brand_bug(work / "bug.png", edl.get("brand", "GTA EVOLUTION"))
    final = out_dir / "final.mp4"
    flt = (f"[0:v][2:v]overlay=0:0[b];color=c=0xFF2E88:s=1080x12:r={FPS}[bar];"
           f"[b][bar]overlay=x='-w+W*t/{total:.3f}':y=H-12:shortest=1[p];[p]ass=captions.ass[v]")
    sh([FFMPEG, "-y", "-v", "error", "-i", "video.mp4", "-i", "audio.wav", "-loop", "1", "-i", "bug.png",
        "-filter_complex", flt, "-map", "[v]", "-map", "1:a", "-t", f"{total:.3f}", *VENC,
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(final.resolve())], cwd=work)
    sh([FFMPEG, "-y", "-v", "error", "-ss", "0.9", "-i", str(final), "-frames:v", "1", "-q:v", "2", str(out_dir / "cover.jpg")])
    (out_dir / "edl.json").write_text(json.dumps(edl, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"file": str(final), "cover": str(out_dir / "cover.jpg"), "duration": round(total, 2), "voice": voice,
            "segments": len(segments), "missing_shots": missing}


if __name__ == "__main__":
    edl_path = Path(sys.argv[1])
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else edl_path.parent
    print(json.dumps(render(json.loads(edl_path.read_text(encoding="utf-8")), out), ensure_ascii=False, indent=2))
