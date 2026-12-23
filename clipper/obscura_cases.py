"""OBSCURA Cases: реальные жёсткие кадры из ОФИЦИАЛЬНЫХ источников США → Short 35–50 с с нашим расследованием.

Источник — только федеральные ведомства (их видео — public domain, 17 U.S.C. §105): Береговая охрана, ФБР, DVIDS.
Чужие нарезки, ТВ-каналы, Court TV, Reuters/AP — НЕЛЬЗЯ (Content ID + «повторный контент»).
Трансформация, без которой YouTube не монетизирует: хук-вопрос, наша озвучка ≥ половины ролика, карточки контекста
(кто/где/когда, источник), итог «что было дальше», чужой кадр не идёт больше ~8 с подряд без нашего текста.

    python -m clipper.obscura_cases [--n 1] [--force]
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db  # noqa: E402

OUT = ROOT / "media" / "obscura_cases"
SOURCES = {   # канал → как подписываем источник
    "https://www.youtube.com/channel/UCZ82FeGyWu0tM0_kBAttAhA/videos": "U.S. Coast Guard",
    "https://www.youtube.com/@FBI/videos": "FBI",
    "https://www.youtube.com/@DVIDS/videos": "DVIDS (U.S. Department of Defense)",
    "https://www.youtube.com/channel/UCXIkr0SRTnZO4_QpZozvCCA/videos": "U.S. Chemical Safety Board",
    "https://www.youtube.com/channel/UCe5dWbxxvQqDAHmyMrEF7Kw/videos": "NTSB (U.S. accident investigators)",
    "https://www.youtube.com/channel/UCJJGP5tnAqV5iaxpXj_J2Qw/videos": "U.S. Department of Justice",
}
DRAMA = re.compile(r"rescue|seiz|cocaine|smuggl|pursuit|chase|capsiz|sink|fire|storm|hurricane|flood|wanted|arrest|"
                   r"fugitive|cartel|drug|non-?compliant|interdict|crash|survivor|missing|hostage|explos|sabotage|spy|blast|collaps|derail|collision|toxic|deadly|fatal|incident|accident|raid|dark web|hack|submerged", re.I)
BORING = re.compile(r"award|ceremony|career|recruit|workout|museum|cup|thanksgiving|holiday|message|roadshow|band|"
                    r"anniversary|graduat|podcast|team|training center|announce|press conference|briefing|board meeting|webinar|elite rescue training|joint rescue forces|statement", re.I)


def ytdlp(*a, timeout=180):
    r = subprocess.run(["yt-dlp", *a], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return r.stdout


def discover(con):
    used = set(json.loads(db.setting(con, "obscura_cases_used") or "[]"))
    items = []
    for url, src in SOURCES.items():
        try:
            out = ytdlp("--flat-playlist", "-I", "1:80", "--print", "%(id)s\t%(duration)s\t%(view_count)s\t%(title)s", url)
        except Exception:
            continue
        for line in out.splitlines():
            p = line.split("\t")
            if len(p) < 4 or p[0] in used:
                continue
            vid, dur, views, title = p[0], float(p[1]) if p[1] not in ("NA", "None") else 0, p[2], p[3]
            if not 25 <= dur <= 1200 or BORING.search(title) or not DRAMA.search(title):
                continue
            v = int(views) if views.isdigit() else 0
            items.append({"id": vid, "dur": dur, "views": v, "title": title, "source": src})
    # лучшие по просмотрам, но источники по очереди: чтобы подряд не шли пять роликов про одно и то же
    items.sort(key=lambda i: -i["views"])
    seen = {}
    for i in items:
        i["turn"] = seen[i["source"]] = seen.get(i["source"], 0) + 1
    return sorted(items, key=lambda i: (i["turn"], -i["views"]))


def fetch(item, work):
    work.mkdir(parents=True, exist_ok=True)
    f = work / "src.mp4"
    if not f.exists():
        ytdlp("-f", "bv*[height<=1080][vcodec^=avc1]+ba[ext=m4a]/b[height<=1080][vcodec^=avc1]/b[height<=1080]", "--merge-output-format", "mp4",
              "-o", str(f), f"https://www.youtube.com/watch?v={item['id']}", timeout=900)
    desc = ytdlp("--skip-download", "--print", "%(upload_date)s\n%(description)s", f"https://www.youtube.com/watch?v={item['id']}")
    return f, desc[:3000]


def sheet(src, dur, work):
    """кадры каждые ~dur/24 с подписью времени → Claude выбирает моменты и проверяет, нет ли жести/детей/трупов"""
    import cv2
    import numpy as np
    cap, tiles, stamps = cv2.VideoCapture(str(src)), [], []
    for k in range(24):
        t = dur * (k + 0.5) / 24
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, fr = cap.read()
        fr = cv2.resize(fr, (320, 180)) if ok else np.zeros((180, 320, 3), np.uint8)
        cv2.rectangle(fr, (0, 0), (92, 30), (0, 0, 0), -1)
        cv2.putText(fr, f"{t:.0f}s", (6, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
        tiles.append(fr)
        stamps.append(round(t, 1))
    if sum(float(t[40:].mean()) > 12 for t in tiles) < 8:
        raise RuntimeError("кадры не читаются (кодек) или видео чёрное")
    img = Path("C:/GTAEvolution/qc_case.jpg")
    grid = np.vstack([np.hstack(tiles[r * 6:(r + 1) * 6]) for r in range(4)])
    cv2.imencode(".jpg", grid, [cv2.IMWRITE_JPEG_QUALITY, 82])[1].tofile(str(img))
    return img


PROMPT = """You are the editor of OBSCURA, a dark investigative YouTube channel (US audience). Read the image {img}:
24 frames (time label top-left) of an OFFICIAL video released by {source}.
Video title: {title}
Upload date + official description:
{desc}

Make a 35–50 second YouTube Short that a viewer can't scroll past, using ONLY facts from the title/description (never invent
names, numbers, outcomes). If the description gives no outcome, say what is officially known.
Rules:
- REJECT (return {{"reject": "reason"}}) if frames are mostly talking heads/ceremony/b-roll with no real action, or if any frame
  shows a dead body, gore, a child's face in distress, or nudity.
- REJECT if the story is about one named or identifiable person who is only accused, not convicted.
- Every sentence must be supported by the title, the description or what is plainly visible in the frames. No assumed actions or feelings.
- If the video is an animation or reconstruction, say so in the first three segments.
- 6–8 segments, 27–45 seconds in total. Segment 1 = hook on the most dramatic frame: max 9 words, an unresolved question or a true
  statement that sounds impossible. Build one story: setup, complication, twist. Hold the twist until the second to last segment.
  The last line should lead naturally back into the first one, because Shorts replay in a loop. No "follow", no "subscribe".
- Write like a calm human narrator: short concrete sentences, one fact each, explain jargon and acronyms in plain words.
- Each segment: "voice" (6–15 spoken words, plain English, our narration) and "t" (start second in the source video, chosen from
  the frame labels, the most dramatic action; each moment used once, in a sensible order).
- "title": ≤70 chars, curiosity, true, max one emoji. "where", "when": 2–5 words each from the description, no ship codes or acronyms (or "").
{tips}
Return ONLY JSON: {{"title":"...","where":"...","when":"...","segments":[{{"voice":"...","t":12.5}}],"outcome":"one sentence"}}"""


def tips():
    try:
        from clipper import radar
        con = db.connect()
        t = radar.brief(con, "obscura", ("titles", "hook", "edit", "avoid"))
        con.close()
        return t.replace("{", "(").replace("}", ")")
    except Exception:  # noqa: BLE001
        return ""


def plan(item, img, desc, fix=""):
    from company import runtimes
    r = runtimes.run_claude_cli(PROMPT.format(img=img, source=item["source"], title=item["title"], desc=desc, tips=tips()) + fix,
                                tier="balanced", toolset="writer", timeout=300)
    m = re.search(r"\{.*\}", r.text or "", re.S)
    if not m:
        raise RuntimeError("редактор не ответил: " + (r.error or r.text or "")[:150])
    return json.loads(m.group(0))


CHECK = """You are a strict fact-checker. Image {img} shows the exact frames used in a short video, numbered by segment.
Official source title: {title}
Official description:
{desc}

Script:
{script}
Short title: {head}

A sentence passes only if the source title or description states it, or the frame with its number plainly shows it. Common traps:
naming an object the source does not name, inventing a cause, a sequence, a result or a feeling, calling an animation real footage,
a frame that does not match its sentence, text that implies guilt of an accused person. The short title must be true as well.
Return ONLY JSON: {{"ok": true or false, "problems": ["segment N: what is unsupported"]}}"""


def verify(item, src, p, desc):
    """отдельный фактчек готового сценария по источнику и по выбранным кадрам → список претензий (пусто = можно)"""
    import cv2
    import numpy as np
    from company import runtimes
    cap, tiles = cv2.VideoCapture(str(src)), []
    for k, g in enumerate(p["segments"], 1):
        row = []
        for dt in (0.3, 2.0):
            cap.set(cv2.CAP_PROP_POS_MSEC, (float(g["t"]) + dt) * 1000)
            ok, fr = cap.read()
            fr = cv2.resize(fr, (480, 270)) if ok else np.zeros((270, 480, 3), np.uint8)
            cv2.rectangle(fr, (0, 0), (56, 44), (0, 0, 0), -1)
            cv2.putText(fr, str(k), (10, 34), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 255, 255), 3)
            row.append(fr)
        tiles.append(np.hstack(row))
    cap.release()
    if len(tiles) % 2:
        tiles.append(np.zeros_like(tiles[0]))
    img = Path("C:/GTAEvolution/qc_case_facts.jpg")
    cv2.imencode(".jpg", np.vstack([np.hstack(tiles[i:i + 2]) for i in range(0, len(tiles), 2)]), [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tofile(str(img))
    script = "\n".join(f"{k}. {g['voice']}" for k, g in enumerate(p["segments"], 1))
    r = runtimes.run_claude_cli(CHECK.format(img=img, title=item["title"], desc=desc, script=script, head=p["title"]),
                                tier="balanced", toolset="writer", timeout=300)
    m = re.search(r"\{.*\}", r.text or "", re.S)
    if not m:
        raise RuntimeError("фактчек не ответил")
    v = json.loads(m.group(0))
    return [] if v.get("ok") is True else (v.get("problems") or ["без объяснения"])


def build(n=1, force=False):
    from clipper.longform import game_running
    while not force and game_running():
        time.sleep(120)
    con = db.init()
    used = json.loads(db.setting(con, "obscura_cases_used") or "[]")
    meta = json.loads(db.setting(con, "obscura_shorts") or "[]")
    made = []
    for item in discover(con):
        if len(made) >= n:
            break
        used.append(item["id"])
        db.set_setting(con, "obscura_cases_used", json.dumps(used[-500:]))
        work = OUT / item["id"]
        try:
            src, desc = fetch(item, work)
            img = sheet(src, item["dur"], work)
            p = plan(item, img, desc)
            bad = [] if p.get("reject") else verify(item, src, p, desc)
            if bad:
                print("  фактчек, правлю:", " | ".join(bad)[:400], flush=True)
                p = plan(item, img, desc, "\n\nYour previous script was: " + json.dumps(p, ensure_ascii=False)
                         + "\nA fact-checker rejected these points; rewrite so every one is fixed, or reject:\n- " + "\n- ".join(bad))
                bad = [] if p.get("reject") else verify(item, src, p, desc)
                if bad:
                    p = {"reject": "фактчек: " + " | ".join(bad)}
        except Exception as e:  # noqa: BLE001
            print("  пропуск", item["title"][:60], str(e)[:120], flush=True)
            if "limit" in str(e).lower() or "не ответил" in str(e):      # Claude недоступен: кейс не сжигаем, ждём следующего запуска
                used.remove(item["id"])
                db.set_setting(con, "obscura_cases_used", json.dumps(used[-500:]))
                break
            (work / "src.mp4").unlink(missing_ok=True)
            continue
        if p.get("reject"):
            print("  отказ:", item["title"][:60], "—", p["reject"][:300], flush=True)
            continue
        from factory.clipping import make as clip_card
        from factory.render import render
        segs = [{"type": "clip", "src": str(src.relative_to(ROOT)), "in": max(0, float(g["t"])), "fill": True,
                 "voice": g["voice"], "min_sec": 2.0, "nat": 0.35} for g in p["segments"]]
        card = clip_card(work / "card.jpg", item["source"], item["title"], p.get("when") or time.strftime("%b %d, %Y"),
                         highlight=" ".join(item["title"].split()[:3]), vertical=True, kicker="OFFICIAL FOOTAGE")
        segs.insert(1, {"type": "image", "src": str(card),
                        "voice": f"This is official {item['source'].split(' (')[0]} footage.", "min_sec": 1.9})
        res = render({"title": p["title"], "lang": "en", "voice": "en-US-AndrewNeural", "brand": "OBSCURA", "music": None,
                      "segments": segs, "cta": None}, work / "out")
        url = f"https://www.youtube.com/watch?v={item['id']}"
        desc_out = (f"{p.get('outcome') or ''}\n\nOfficial footage: {item['source']} — {url}\n"
                    f"U.S. federal government work (public domain). Narration and analysis: OBSCURA.\n\n"
                    f"#shorts #truecrime #realfootage #obscura #news")
        meta.append({"news": True, "case": True, "headline": item["title"], "hook": p["title"], "desc": desc_out,
                     "score": 110 + time.time() / 1e9, "file": str(Path(res["file"]).relative_to(ROOT)),
                     "created": time.time()})
        db.set_setting(con, "obscura_shorts", json.dumps(meta, ensure_ascii=False))
        made.append((p["title"], res["file"], res["duration"]))
        print("ГОТОВО", p["title"], res["duration"], res["file"], flush=True)
    db.log(con, "report", f"OBSCURA Cases: собрано {len(made)} Shorts из официальных кадров", "mgr-obscura")
    return made


def promote(con):
    """кейс важнее новости об ИИ: ставим его на ближайший слот, новость уезжает в конец очереди (≤2 в день сохраняется)"""
    from datetime import datetime, timedelta, timezone
    from clipper.youtube_agent import api
    meta = json.loads(db.setting(con, "obscura_shorts") or "[]")
    soon = datetime.now(timezone.utc) + timedelta(hours=2)
    when = lambda m: datetime.fromisoformat(m["uploaded"]["at"].replace("Z", "+00:00")).astimezone(timezone.utc)
    ahead = sorted((m for m in meta if m.get("uploaded") and when(m) > soon), key=when)
    slots = [m["uploaded"]["at"] for m in ahead]
    order = [m for m in ahead if m.get("case")] + [m for m in ahead if not m.get("case")]
    yt, moved = api("obscura"), 0
    for m, at in zip(order, slots):
        if m["uploaded"]["at"] == at:
            continue
        ts = datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        yt.videos().update(part="status", body={"id": m["uploaded"]["id"], "status": {
            "privacyStatus": "private", "publishAt": ts, "selfDeclaredMadeForKids": False}}).execute()
        m["uploaded"]["at"] = at
        db.set_setting(con, "obscura_shorts", json.dumps(meta, ensure_ascii=False))
        moved += 1
    return moved


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=1)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--upload", action="store_true")
    a = ap.parse_args()
    for t in build(a.n, a.force):
        print(t)
    if a.upload:
        from clipper.obscura_shorts import upload
        c_ = db.init()
        print("загружено", upload(c_), "· переставлено", promote(c_))
