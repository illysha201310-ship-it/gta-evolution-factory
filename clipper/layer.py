"""Свой слой на каждом клипе (правило YouTube с 01.10.2026: оригинальность; 16.07.2026: шаблонный контент демонетизируется).
Что добавляем: голос рассказчика с КОНТЕКСТОМ/историей (не пересказ картинки: кто это, что на кону, почему важно) +
крупная подпись-контекст сверху на первые секунды, оригинальный звук приглушён под голос. Длина клипа не меняется.
Текст: Claude (fast) по транскрипту и названию; если недоступен — честный шаблон с именем стримера и ставкой момента.

    from clipper.layer import layered
    path = layered(con, clip_dict, lang)      # → готовый файл или None (тогда берётся исходный)
"""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

OUT = ROOT / "media" / "layered"
NOWIN = 0x08000000 if sys.platform == "win32" else 0
LOW = 0x00004000 if sys.platform == "win32" else 0
VOICE = {"ru": "ru-RU-DmitryNeural", "en": "en-US-AndrewNeural"}
FONT = "C:/Windows/Fonts/impact.ttf"


def context_line(c, lang):
    """короткая подпись живым языком (≤ 8 слов) или None — лучше без подписи, чем с нейросетевой водой"""
    tr = (c.get("transcript") or "")[:1200]
    if len(tr.split()) < 12:
        return None
    try:
        from company import runtimes
        prompt = (f"Short clip of streamer {c['streamer']} ({c.get('category') or 'game'}). Write the on-screen text a funny human editor "
                  f"would put in the first 2 seconds, in {'Russian' if lang == 'ru' else 'casual American English'}.\n"
                  "RULES: 3 to 7 words. Plain spoken words, lowercase except names. Name the CONCRETE thing from the transcript (an object, "
                  "a promise, a mistake); do not reveal the ending. BANNED: disaster, chaos, epic, insane, catastrophic, ultimate, unexpected, "
                  "stakes, катастрофа, хаос, эпичный, невероятный, неожиданный, ставки, and any hype adjective. No emoji, quotes, hashtags or "
                  "final period. Nothing that is not in the transcript. Do not guess anyone's gender. No profanity, nothing sexual. If the transcript is garbled or there is no clear concrete moment, "
                  "answer exactly SKIP.\n"
                  f"Transcript: {tr}\nAnswer with the text only.")
        r = runtimes.run_claude_cli(prompt, tier="balanced", timeout=90)
        line = (r.text or "").strip().splitlines()[0].strip(' "«».') if r.ok and (r.text or "").strip() else ""
        if 2 <= len(line.split()) <= 8 and "SKIP" not in line.upper():
            return line
    except Exception:
        pass
    return None


def _caption_png(path, text):
    W, H = 1080, 1920
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    f = ImageFont.truetype(FONT, 70)
    words, lines, cur = text.upper().split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) > W - 140 and cur:
            lines.append(cur)
            cur = w
        else:
            cur = t
    lines.append(cur)
    y = 150                                           # над лицом, не на нём
    for ln in lines[:2]:
        tw = d.textlength(ln, font=f)
        d.rounded_rectangle(((W - tw) / 2 - 24, y - 10, (W + tw) / 2 + 24, y + 92), 18, fill=(8, 6, 14, 200))
        d.text((W / 2, y + 41), ln, font=f, fill=(255, 216, 77), anchor="mm", stroke_width=3, stroke_fill=(0, 0, 0))
        y += 108
    im.save(path)


def layered(con, c, lang):
    src = ROOT / (c.get("file_path") or "")
    if not src.exists() or (c.get("source_id") or "").startswith(("mmap:", "compile:", "mix:")):
        return None                                   # подборки и Moment Map — уже наш монтаж
    if (src.parent / "clean.json").exists():
        return None                                   # чистый стиль: надпись уже в монтаже
    lang = "ru" if (lang or "ru").startswith("ru") else "en"
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / f"{c['id']}_{lang}_cap2.mp4"
    if out.exists():
        return out
    from factory import audio
    line = context_line(c, lang)
    if not line:
        return None                                   # сказать нечего — клип идёт без подписи
    work = OUT / f"w{c['id']}"
    work.mkdir(exist_ok=True)
    vo = work / "vo.mp3"
    if True:                                   # без ИИ-голоса на клипах (решение владельца 03.12) — только подпись
        dur = 2.6
        vo = None
    else:
        dur, _ = audio.tts(line, audio.pick_voice(VOICE[lang], line), vo, rate="+8%")
    _caption_png(work / "cap.png", line)
    hold = dur + 0.4
    flt = (f"[1:v]format=rgba,fade=t=out:st={hold - 0.35:.2f}:d=0.35:alpha=1[cap];"
           f"[0:v]eq=brightness=-0.10:enable='lt(t,{hold:.2f})'[v0];[v0][cap]overlay=0:0:enable='lt(t,{hold:.2f})'[v];"
           f"[0:a]volume='if(lt(t,{hold:.2f}),0.22,1)':eval=frame[a0];[2:a]adelay=150|150,volume=1.6[vo];"
           f"[a0][vo]amix=inputs=2:duration=first:normalize=0[a]")
    if vo is None:
        flt = (f"[1:v]format=rgba,fade=t=out:st={hold - 0.35:.2f}:d=0.35:alpha=1[cap];"
               f"[0:v][cap]overlay=0:0:enable='lt(t,{hold:.2f})'[v];[0:a]anull[a]")
        vo = work / "cap.png"                   # заглушка-вход, в фильтре не используется
    p = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-loop", "1", "-i", str(work / "cap.png"), "-i", str(vo),
                        "-filter_complex", flt, "-map", "[v]", "-map", "[a]", "-shortest", "-c:v", "h264_nvenc", "-preset", "p5",
                        "-cq", "21", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=NOWIN | LOW)
    if p.returncode or not out.exists():
        out.unlink(missing_ok=True)
        return None
    (work / "line.json").write_text(json.dumps({"line": line}, ensure_ascii=False), encoding="utf-8")
    return out
