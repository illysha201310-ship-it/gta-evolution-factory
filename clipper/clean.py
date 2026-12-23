"""Чистый монтаж по примеру владельца (04.12.2026): камера ≈43% сверху, жёлтая надпись 2–3 слова, ник с иконкой Twitch,
крупная игра снизу, без субтитров и плашек. Паузы вырезаны, ролик зациклен: последняя фраза перетекает в первую.

Правило: режем только паузы и края. Слова внутри фраз НЕ вырезаем и НЕ переставляем — склейка не должна менять смысл сказанного.
A/B: половина новых Dota-клипов в этом стиле, половина в старом (старый дал 18K у Nix). Метка — файл clean.json рядом с клипом.

    python -m clipper.clean report        сравнение двух стилей
"""
import json
import re
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

W, H, CAM = 1080, 1920, 826
FONT = "C:/Windows/Fonts/ariblk.ttf"


def wanted(credit, out_dir):
    """стиль включён для Dota-стримеров, каждый второй клип"""
    try:
        conf = json.loads((ROOT / "clipper" / "config.json").read_text(encoding="utf-8"))
        login = credit.rstrip("/").split("/")[-1].lower()
        dota = {c["login"] for c in conf["channels"] if c.get("game") == "Dota 2"}
        if login not in dota:
            return True                                # GTA/IRL: всегда обрезаем до сути (классика давала одинаковые 35 с)
        return zlib.crc32(Path(out_dir).name.encode()) % 2 == 0
    except Exception:
        return False


def is_dota(login):
    conf = json.loads((ROOT / "clipper" / "config.json").read_text(encoding="utf-8"))
    return login.lower() in {c["login"] for c in conf["channels"] if c.get("game") == "Dota 2"}


def plan(words, length, name, lang):
    """надпись + границы ролика так, чтобы конец перетекал в начало"""
    base = {"title": "", "a": max(0.0, words[0]["s"] - 0.2) if words else 0.0, "b": min(length, words[-1]["e"] + 0.25) if words else length}
    if len(words) < 12:
        return base
    txt = " ".join(f"{i}:{w['w']}" for i, w in enumerate(words))
    tips = ""
    try:
        from clipper import radar
        from company import db
        con = db.connect()
        tips = radar.brief(con, radar.group(lang), ("hook", "edit", "avoid"))
        con.close()
    except Exception:
        pass
    prompt = (f"Фрагмент стрима {name}. Слова пронумерованы. Подбери:\n"
              f"title — надпись на экран на {'русском' if lang == 'ru' else 'английском'}, 1–3 слова, смешно и по делу, без мата, без кликбейтных прилагательных;\n"
              "start и end — номера первого и последнего слова ролика. Больше половины зрителей смахивают ролик в первую секунду, поэтому start — сразу крик, спор, неожиданная фраза или вопрос, понятные без контекста; никаких приветствий, раздумий и подводки. Закончи так, чтобы последняя фраза "
              "по смыслу перетекала в первую (зритель не замечает, что ролик начался заново). Развязка должна остаться внутри.\n"
              f"Длина между start и end: 18–30 секунд, короче лучше: ролики до 30 с досматривают на 66%, а 36-секундные на 45% (весь фрагмент {length:.0f} с). Не искажай смысл сказанного.\n"
              f'{tips}\nВерни ТОЛЬКО JSON {{"title":"...","start":0,"end":0}}\n{txt[:6000]}')
    try:
        from company import runtimes
        r = runtimes.run_claude_cli(prompt, tier="balanced", timeout=120)
        p = json.loads(re.search(r"\{.*\}", r.text, re.S).group(0))
        i, j = int(p["start"]), int(p["end"])
        a, b = max(0.0, words[i]["s"] - 0.12), min(length, words[j]["e"] + 0.08)
        if 12 <= b - a <= 36:
            base.update(a=a, b=b)
        t = str(p.get("title") or "").strip(" .«»\"")
        if t and len(t.split()) <= 4:
            base["title"] = t
    except Exception:
        pass
    return base


def keeps(words, a, b):
    """куски ролика без длинных пауз: пауза > 1,1 с сжимается до 0,45 с; вырезаем не больше 30% длины"""
    out, cur, cut = [], a, 0.0
    ws = [w for w in words if w["e"] > a and w["s"] < b]
    for x, y in zip(ws, ws[1:]):
        gap = y["s"] - x["e"]
        if gap > 1.1 and cut + gap - 0.45 < 0.3 * (b - a) and x["e"] + 0.25 - cur > 0.8 and len(out) < 10:
            out.append((cur, x["e"] + 0.25))
            cur = y["s"] - 0.2
            cut += gap - 0.45
    out.append((cur, b))
    return out


def overlay(path, title, nick):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if title:
        size = 64
        while size > 36 and d.textlength(title.upper(), font=ImageFont.truetype(FONT, size)) > W - 120:
            size -= 3
        d.text((W / 2, CAM - 122), title.upper(), font=ImageFont.truetype(FONT, size), fill=(255, 240, 0), anchor="mm", stroke_width=6, stroke_fill=(0, 0, 0))
    y = CAM - 68
    d.rectangle((0, y, 78, y + 66), fill=(145, 70, 255))                       # значок площадки
    d.rounded_rectangle((20, y + 14, 60, y + 46), 5, fill=(255, 255, 255))
    d.polygon([(30, y + 46), (30, y + 57), (41, y + 46)], fill=(255, 255, 255))
    d.rectangle((33, y + 22, 37, y + 36), fill=(145, 70, 255))
    d.rectangle((45, y + 22, 49, y + 36), fill=(145, 70, 255))
    d.text((94, y + 32), nick, font=ImageFont.truetype(FONT, 46), fill=(255, 255, 255), anchor="lm", stroke_width=5, stroke_fill=(0, 0, 0))
    im.save(path)


def swears(words, a=0.0, b=1e9):
    """слова с матом (тот же словарь, что маскирует субтитры)"""
    from clipper.editor import mask
    return [w for w in words if a <= w["s"] < b and mask(w["w"]) != w["w"]]


def layout(src, cam, cuts, title, nick, out, work, words=()):
    """вертикаль 1080x1920 из горизонтального исходника; cuts — куски (a, b)"""
    from clipper.editor import sh
    sw, sh_ = [int(v) for v in sh(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0",
                                   str(src)]).strip().split(",")[:2]]
    cx, cy, cw, ch = cam
    gh = H - CAM
    gw = min(sw, int(sh_ * W / gh) // 2 * 2)
    png = Path(work) / "clean_ov.png"
    overlay(png, title, nick)
    bad = "+".join(f"between(t,{max(0.0, w['s'] - 0.04):.2f},{w['e'] + 0.04:.2f})" for w in swears(words)[:40])
    n = len(cuts)
    fc = f"[0:a]{'volume=0:enable=' + chr(39) + bad + chr(39) if bad else 'anull'},asplit={n}" + "".join(f"[s{i}]" for i in range(n)) + ";"   # мат глушим
    fc += "".join(f"[0:v]trim={a:.3f}:{b:.3f},setpts=PTS-STARTPTS[v{i}];[s{i}]atrim={a:.3f}:{b:.3f},asetpts=PTS-STARTPTS,"
                 f"afade=t=in:d=0.02,afade=t=out:st={max(0.0, b - a - 0.02):.3f}:d=0.02[a{i}];" for i, (a, b) in enumerate(cuts))
    fc += "".join(f"[v{i}][a{i}]" for i in range(len(cuts))) + f"concat=n={len(cuts)}:v=1:a=1[vv][aa];"
    fc += (f"[vv]split=2[p][q];[p]crop={cw}:{ch}:{cx}:{cy},scale={W}:{CAM}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{CAM},"
           f"unsharp=5:5:0.6[cam];[q]crop={gw}:{sh_}:{(sw - gw) // 2}:0,scale={W}:{gh}:flags=lanczos,unsharp=5:5:0.5[game];"
           f"[cam][game]vstack[s];[s][1:v]overlay=0:0,setsar=1,format=yuv420p[v];[aa]loudnorm=I=-14:TP=-1.5:LRA=11[a]")
    sh(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-i", str(png), "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
        "-c:v", "h264_nvenc", "-preset", "p6", "-cq", "20", "-maxrate", "12M", "-bufsize", "24M", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart", str(out)])


def compose(raw, words, cam, length, credit, out, out_dir, lang):
    """для editor.make_clip: True, если клип собран в чистом стиле"""
    nick = credit.rstrip("/").split("/")[-1]
    p = plan(words, length, nick, lang)
    cuts = keeps(words, p["a"], p["b"])
    inside = [w for w in words if p["a"] <= w["s"] < p["b"]]
    if sum(b - a for a, b in cuts) < 14 or len(swears(inside)) > 0.14 * max(1, len(inside)):
        return False                                  # слишком коротко или почти сплошной мат
    layout(raw, cam, cuts, p["title"], nick, out, out_dir, words)
    if not is_dota(nick):                             # A/B «начало с пика»: каждый второй клип (Dota не трогаем, там своё сравнение)
        from clipper import peak
        peak.apply(out, out_dir, zlib.crc32(Path(out_dir).name.encode()) % 2 == 0, sum(b - a for a, b in cuts))
    (Path(out_dir) / "clean.json").write_text(json.dumps({"title": p["title"], "cuts": cuts}, ensure_ascii=False), encoding="utf-8")
    return True


def report():
    from company import db
    con = db.init()
    up = json.loads(db.setting(con, "yt_uploaded_dota1") or "{}")
    st = {v["id"]: v for v in json.loads(db.setting(con, "yt_stats_dota1") or "[]")}
    res = {"чистый": [], "старый": []}
    for cid, vid in up.items():
        r = con.execute("SELECT file_path, created_at FROM clips WHERE id=?", (int(cid),)).fetchone()
        v = st.get(vid)
        if r and v and v.get("status") == "public" and r[1] > 1796425200:          # клипы с 05.12.2026
            res["чистый" if (ROOT / r[0]).parent.joinpath("clean.json").exists() else "старый"].append(v.get("views", 0))
    for k, x in res.items():
        print(k, len(x), "роликов, медиана", sorted(x)[len(x) // 2] if x else "—")


if __name__ == "__main__":
    report()
