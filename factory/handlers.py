"""Local (code) agents: Asset Librarian, Video Editor, QA Technical Checker.
Return (ok, report_markdown, error)."""
import json
import re
import shutil
import subprocess
from pathlib import Path

from company import db

ROOT = Path(__file__).resolve().parent.parent
INBOX = ROOT / "media" / "inbox"
LIB = ROOT / "media" / "library"
OUT = ROOT / "output"
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".avi"}


def run(con, task):
    kind = task["kind"]
    if kind == "render":
        return render_task(con, task)
    if kind == "qa_tech":
        return qa_task(con, task)
    if kind == "assets_scan":
        return scan_inbox(con, task)
    return False, "", f"no local handler for kind '{kind}'"


def _upstream_outputs(con, task):
    ids = json.loads(task["depends_on"] or "[]")
    return [dict(r) for r in con.execute(f"SELECT * FROM tasks WHERE id IN ({','.join('?'*len(ids))})", ids)] if ids else []


EDL_RE = re.compile(r"```edl\s*(\{.*?\})\s*```", re.S)


def render_task(con, task):
    from . import render
    edl = None
    for up in _upstream_outputs(con, task):
        m = EDL_RE.search(up.get("output") or "")
        if m:
            edl = json.loads(m.group(1))
            break
    if edl is None and task["input"]:
        try:
            edl = json.loads(task["input"])
        except json.JSONDecodeError:
            pass
    if not edl:
        return False, "", "no EDL found in upstream output (expected ```edl {...}``` block)"
    vid = db.insert(con, "videos", title=edl.get("title", "untitled"), lang=edl.get("lang", "ru"), stage="production",
                    edl=edl, is_test=int(bool(edl.get("is_test"))), updated_at=db.now())
    out_dir = OUT / f"video_{vid:04d}"
    res = render.render(edl, out_dir)
    db.update(con, "videos", vid, file_path=res["file"], duration=res["duration"], stage="qa", updated_at=db.now())
    db.log(con, "render", f"Отрендерен ролик #{vid} «{edl.get('title')}» ({res['duration']} сек)", task["agent_id"], task["id"],
           {"video_id": vid})
    miss = res["missing_shots"]
    rep = (f"# Рендер ролика #{vid}\n\n- Файл: `{res['file']}`\n- Длительность: {res['duration']} сек, сегментов: {res['segments']}\n"
           f"- Обложка: `{res['cover']}`\n- Голос: {res.get('voice')}" +
           (f" (запасной: основной {edl.get('voice')} недоступен)" if res.get('voice') != edl.get('voice') else "") +
           f"\n- Не хватает кадров: {len(miss)}" + ("".join(f"\n  - {m}" for m in miss) if miss else "")
           + f"\n\nVIDEO_ID={vid}")
    return True, rep, ""


def ffprobe(path):
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "stream=codec_type,width,height,r_frame_rate,codec_name:format=duration,bit_rate",
                        "-of", "json", str(path)], capture_output=True, text=True)
    return json.loads(p.stdout or "{}")


def qa_checks(path):
    info = ffprobe(path)
    v = next((s for s in info.get("streams", []) if s["codec_type"] == "video"), {})
    a = next((s for s in info.get("streams", []) if s["codec_type"] == "audio"), None)
    dur = float(info.get("format", {}).get("duration", 0))
    lufs = None
    p = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path), "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", p.stderr)
    if m:
        lufs = float(m[-1])
    p2 = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path), "-vf", "blackdetect=d=0.5:pix_th=0.08",
                         "-af", "silencedetect=n=-45dB:d=1.5", "-f", "null", "-"],
                        capture_output=True, text=True, encoding="utf-8", errors="replace")
    blacks = len(re.findall(r"black_start", p2.stderr))
    silences = len(re.findall(r"silence_start", p2.stderr))
    checks = [
        ("Разрешение 1080x1920", v.get("width") == 1080 and v.get("height") == 1920, f"{v.get('width')}x{v.get('height')}"),
        ("Кодек H.264", v.get("codec_name") == "h264", v.get("codec_name")),
        ("Аудиодорожка есть", a is not None, a and a.get("codec_name")),
        ("Длительность 10–180 сек", 10 <= dur <= 180, f"{dur:.1f} сек"),
        ("Громкость −14 ±1.5 LUFS", lufs is not None and abs(lufs + 14) <= 1.5, f"{lufs} LUFS"),
        ("Нет чёрных кадров >0.5с", blacks == 0, f"{blacks} шт."),
        ("Нет тишины >1.5с", silences == 0, f"{silences} шт."),
    ]
    return checks, {"duration": dur, "lufs": lufs}


def qa_task(con, task):
    vid = None
    for up in _upstream_outputs(con, task):
        m = re.search(r"VIDEO_ID=(\d+)", up.get("output") or "")
        if m:
            vid = int(m.group(1))
    if not vid:
        return False, "", "no VIDEO_ID in upstream"
    v = con.execute("SELECT * FROM videos WHERE id=?", (vid,)).fetchone()
    checks, meta = qa_checks(v["file_path"])
    passed = all(c[1] for c in checks)
    qa = {"tech": [{"check": c[0], "ok": bool(c[1]), "value": str(c[2])} for c in checks], "tech_pass": passed}
    db.update(con, "videos", vid, qa=qa, updated_at=db.now())
    rep = f"# Техконтроль ролика #{vid}: {'PASS' if passed else 'FAIL'}\n\n| Проверка | Итог | Значение |\n|---|---|---|\n" + \
          "\n".join(f"| {c[0]} | {'✅' if c[1] else '❌'} | {c[2]} |" for c in checks) + f"\n\nVIDEO_ID={vid}"
    db.log(con, "qa", f"Техконтроль ролика #{vid}: {'PASS' if passed else 'FAIL'}", task["agent_id"], task["id"])
    if not passed:
        return False, rep, "technical QA failed: " + ", ".join(c[0] for c in checks if not c[1])
    return True, rep, ""


def scan_inbox(con, task):
    INBOX.mkdir(parents=True, exist_ok=True)
    LIB.mkdir(parents=True, exist_ok=True)
    items = []
    for f in sorted(INBOX.iterdir()):
        if f.suffix.lower() not in VIDEO_EXT:
            continue
        info = ffprobe(f)
        dur = float(info.get("format", {}).get("duration", 0))
        dest = LIB / f.name
        shutil.move(str(f), dest)
        thumb = LIB / (f.stem + ".jpg")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(min(2, dur / 2)), "-i", str(dest), "-frames:v", "1",
                        "-vf", "scale=480:-1", str(thumb)])
        db.insert(con, "knowledge", kind="asset", title=f.name, body=json.dumps({"path": str(dest.relative_to(ROOT)),
                  "duration": dur, "thumb": str(thumb.relative_to(ROOT))}, ensure_ascii=False), agent_id="asset-librarian",
                  task_id=task["id"])
        items.append(f"- {f.name} ({dur:.1f} сек)")
    rep = "# Медиатека\n\n" + ("\n".join(items) if items else "Новых файлов в media/inbox нет.")
    return True, rep, ""
