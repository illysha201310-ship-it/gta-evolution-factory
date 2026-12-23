"""Sound Designer tools: neural TTS with word timings, synthesized SFX and music bed.
Everything here is generated locally or via free edge-tts — no copyrighted audio."""
import asyncio
import json
import subprocess
from pathlib import Path

FFMPEG = "ffmpeg"


def sh(args, cwd=None):
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=cwd)
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {' '.join(map(str, args))[:300]}\n{p.stderr[-1500:]}")
    return p


def probe_duration(path):
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    try:
        return float(p.stdout.strip())
    except ValueError:
        return 0.0


async def _tts(text, voice, out_mp3, rate):
    import edge_tts
    words = []
    com = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
    with open(out_mp3, "wb") as f:
        async for chunk in com.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                words.append({"start": chunk["offset"] / 1e7, "end": (chunk["offset"] + chunk["duration"]) / 1e7,
                              "word": chunk["text"]})
    return words


def tts(text, voice, out_mp3, rate="+12%"):
    """Returns (duration_sec, words[]) — words carry real timings for captions."""
    out_mp3 = Path(out_mp3)
    cache = out_mp3.with_suffix(".words.json")
    if out_mp3.exists() and cache.exists():
        return probe_duration(out_mp3), json.loads(cache.read_text(encoding="utf-8"))
    last = None
    for attempt in range(3):  # the free endpoint fails transiently; retry with backoff
        try:
            words = asyncio.run(_tts(text, voice, str(out_mp3), rate))
            break
        except Exception as e:
            last = e
            import time
            time.sleep(2 + attempt * 3)
    else:
        raise RuntimeError(f"TTS failed after retries: {last}")
    cache.write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")
    return probe_duration(out_mp3), words


FALLBACKS = {
    "ru": ["ru-RU-DmitryNeural", "ru-RU-SvetlanaNeural"],
    "de": ["de-DE-ConradNeural", "de-DE-KillianNeural", "de-DE-KatjaNeural"],
    "en": ["en-US-GuyNeural", "en-US-AndrewNeural", "en-US-AriaNeural"],
}


def pick_voice(preferred, probe_text):
    """The free endpoint sometimes refuses a specific voice. Probe the preferred voice with real
    text from the video; fall back to another voice of the same language for the WHOLE video."""
    lang = preferred.split("-")[0]
    chain = [preferred] + [v for v in FALLBACKS.get(lang, []) if v != preferred]
    import tempfile
    for v in chain:
        for attempt in range(2):
            try:
                with tempfile.TemporaryDirectory() as td:
                    asyncio.run(_tts(probe_text[:120], v, str(Path(td) / "p.mp3"), "+8%"))
                return v
            except Exception:
                import time
                time.sleep(1.5)
    raise RuntimeError(f"no working TTS voice among {chain}")


def make_sfx(dirpath):
    """Synthesize whoosh / hit / riser once. Pure math, royalty-free by construction."""
    d = Path(dirpath)
    d.mkdir(parents=True, exist_ok=True)
    specs = {
        "whoosh.wav": "anoisesrc=d=0.45:c=pink:a=0.6,bandpass=f=1200:w=900,afade=t=in:d=0.18,afade=t=out:st=0.2:d=0.25,"
                      "aecho=0.6:0.4:40:0.3",
        "hit.wav": "sine=f=55:d=0.5,volume=2.2,afade=t=out:st=0.05:d=0.45,lowpass=f=300",
        "riser.wav": "anoisesrc=d=1.2:c=white:a=0.25,highpass=f=800,afade=t=in:d=1.1,afade=t=out:st=1.1:d=0.1",
    }
    for name, f in specs.items():
        out = d / name
        if not out.exists():
            sh([FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", f, "-ar", "44100", "-ac", "2", str(out)])
    return {k.split(".")[0]: d / k for k in specs}


def make_music_bed(out_wav, duration):
    """Dark synthwave-ish pad + soft pulse, generated (no samples). Mixed low under voice."""
    dur = max(1.0, duration)
    expr = ("0.10*sin(2*PI*55*t)+0.07*sin(2*PI*82.4*t)+0.05*sin(2*PI*110*t+sin(2*PI*0.2*t))"
            "+0.05*sin(2*PI*164.8*t)*(0.5+0.5*sin(2*PI*0.25*t))"
            "+0.12*sin(2*PI*45*t)*exp(-8*mod(t,0.5))")
    sh([FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", f"aevalsrc='{expr}':s=44100:d={dur:.2f}",
        "-af", "lowpass=f=1800,afade=t=in:d=1,afade=t=out:st=" + f"{max(0, dur - 1.2):.2f}" + ":d=1.2",
        "-ac", "2", str(out_wav)])
    return Path(out_wav)
