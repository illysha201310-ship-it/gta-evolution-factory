"""КОНТРОЛЁР РАДАРА: дотошный сотрудник. Каждый час смотрит, работает ли то, что советует радар, и не отстаёт, пока не починят.

1. Радар свежий? Отложка не пустая? Доступы живы? Фабрика что-то выпускает?
2. Что может, чинит сам: перезапускает радар, заказывает ролики для пустого канала (не чаще раза в 6 часов).
3. Помнит, сколько дней висит каждая проблема.
4. Считает просмотры за сутки, лучший и слабый ролик, итог проверки «начало с пика».
ИИ не вызывает: только цифры из базы, поэтому токены не тратит. Говорит с владельцем через clipper.boss.

    python -m clipper.radar_keeper [--print]
"""
import json
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db  # noqa: E402

NAMES = {"dota1": "ZXC Moments", "ru2": "GTA 6 Приколы", "us3": "GTA 6 Unseen", "us2": "Vice City Daily",
         "en2": "Chat Went Crazy", "en": "Chat Went Crazy fun", "obscura": "OBSCURA"}
REFILL = {"us3": "mix_run_en", "ru2": "mix_run_ru", "dota1": "mix_run_dota", "obscura": "obscura_cases_run"}   # чем наполнить пустой канал
H = 3600


def load(con, k, d):
    try:
        return json.loads(db.setting(con, k) or d)
    except ValueError:
        return json.loads(d)


def ts(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()


def schedule(con):
    """[(когда, слот, название)] — всё, что ещё выйдет само"""
    now, out = time.time(), []
    for s in NAMES:
        if s == "obscura":
            out += [(ts(m["uploaded"]["at"]), s, m["uploaded"].get("title") or m.get("title") or "") for m in load(con, "obscura_shorts", "[]")
                    if m.get("uploaded") and m["uploaded"].get("at")]
            continue
        names = {v["id"]: v["title"] for v in load(con, f"yt_stats_{s}", "[]")}
        out += [(ts(at), s, names.get(vid, "")) for vid, at in load(con, f"yt_sched_map_{s}", "{}").items() if at and at[0].isdigit()]
    return sorted(x for x in out if x[0] > now)


def gained(con, now):
    """просмотры за сутки по каждому ролику; None — ещё не с чем сравнить"""
    cur = {v["id"]: (v["views"], s, v["title"]) for s in NAMES for v in load(con, f"yt_stats_{s}", "[]") if v.get("status") == "public"}
    snaps = [x for x in load(con, "keeper_snaps", "[]") if now - x["ts"] < 40 * H]
    if not snaps or now - snaps[-1]["ts"] > 0.9 * H:
        snaps.append({"ts": now, "v": {i: c[0] for i, c in cur.items()}})
    db.set_setting(con, "keeper_snaps", json.dumps(snaps))
    old = [x for x in snaps if 20 * H <= now - x["ts"] <= 36 * H]
    if not old:
        return None
    base = min(old, key=lambda x: abs(now - x["ts"] - 24 * H))["v"]
    return sorted(((c[0] - base.get(i, 0), c[1], c[2]) for i, c in cur.items()), reverse=True)


def experiment(con):
    """«начало с пика» против обычного начала: только клипы, где громкий момент вообще был, и старше 48 часов"""
    res = {True: [], False: []}
    for s in NAMES:
        st = {v["id"]: v for v in load(con, f"yt_stats_{s}", "[]")}
        for cid, vid in load(con, f"yt_uploaded_{s}", "{}").items():
            v = st.get(vid)
            if not v or v.get("status") != "public" or time.time() - ts(v["at"]) < 48 * H:
                continue
            r = con.execute("SELECT file_path FROM clips WHERE id=?", (int(cid),)).fetchone()
            f = ROOT / r[0] if r and r[0] else None
            if f and (f.parent / "peak.json").exists():
                m = json.loads((f.parent / "peak.json").read_text(encoding="utf-8"))
                if m.get("spot"):
                    res[bool(m["peak"])].append(v["views"])
    return {"peak": len(res[True]), "plain": len(res[False]), "peak_med": statistics.median(res[True]) if res[True] else 0,
            "plain_med": statistics.median(res[False]) if res[False] else 0}


def again(con, job, now, gap=6 * H):
    """заказать разовую задачу ещё раз, но не чаще раза в 6 часов"""
    tries = load(con, "keeper_tries", "{}")
    if now - max(tries.get(job, 0), float(db.setting(con, job) or 0)) < gap:
        return False
    tries[job] = now
    db.set_setting(con, "keeper_tries", json.dumps(tries))
    db.set_setting(con, job, "0")                      # супервизор увидит и запустит
    return True


def shift_hours():
    """сколько часов без перерыва работает фабрика"""
    import psutil
    for p in psutil.process_iter(["cmdline", "create_time"]):
        if "clipper.supervisor" in (p.info["cmdline"] or []):
            return (time.time() - p.info["create_time"]) / H
    return 0


def check(con):
    now, found = time.time(), []                       # (ключ, текст, что делается, нужен владелец)
    from clipper.daily_report import token_days
    for s, d in token_days().items():
        if d is not None and d < 3:
            found.append((f"access:{s}", f"{NAMES[s]}: " + ("доступ к YouTube отключился, ролики не выходят" if d <= 0 else f"доступ пропадёт через {d:.0f} дн."),
                          "Нужен твой вход в Google. Напиши Claude «открой вход».", True))
    plan = schedule(con)
    for s in NAMES:
        mine = [t for t, slot, _ in plan if slot == s]
        if not mine or mine[0] - now > 30 * H:
            job = REFILL.get(s)
            ordered = bool(job) and not any(k == f"access:{s}" for k, *_ in found) and again(con, job, now)
            found.append((f"empty:{s}", f"{NAMES[s]}: " + ("нет роликов в отложке" if not mine else "перерыв больше суток"),
                          "Заказал новый ролик, фабрика соберёт, когда ты не играешь." if ordered else
                          "Недавно уже собирал, попробую ещё раз через несколько часов." if job else "Жду подходящих моментов со стримов.", False))
    if now - float(db.setting(con, "radar_run") or 0) > 30 * H:
        again(con, "radar_run", now)
        found.append(("radar", "Радар больше суток не обновлял правила", "Запустил его заново.", False))
    made = con.execute("SELECT COUNT(*) FROM clips WHERE created_at>?", (now - 36 * H,)).fetchone()[0]
    if not made and shift_hours() > 3:                 # только что включили ноутбук: клипам ещё неоткуда взяться
        found.append(("clips", "За полтора дня не нарезано ни одного клипа", "Если ноутбук был включён, покажи это Claude.", True))
    if con.execute("SELECT 1 FROM events WHERE message LIKE '%OAuth session expired%' AND ts>?", (now - 24 * H,)).fetchone():
        found.append(("claude", "Фабрика вышла из аккаунта Claude, поэтому названия и отбор стоят", "Открой PowerShell и введи: claude login", True))

    old, books = load(con, "keeper_open", "{}"), {}
    for k, text, act, owner in found:
        since = old.get(k, {}).get("since", now)
        books[k] = {"since": since, "text": text, "act": act, "owner": owner, "told": old.get(k, {}).get("told", 0)}
    for k in old.keys() - books.keys():
        db.log(con, "report", f"Контролёр радара: решено — {old[k]['text']}", "radar-keeper")
    for k in books.keys() - old.keys():
        db.log(con, "risk", f"Контролёр радара: {books[k]['text']}", "radar-keeper")
    db.set_setting(con, "keeper_open", json.dumps(books, ensure_ascii=False))
    g = gained(con, now)
    rep = {"ts": now, "gain": None if g is None else sum(max(0, x[0]) for x in g), "top": [list(x) for x in (g or [])[:3] if x[0] > 0], "ab": experiment(con)}
    db.set_setting(con, "keeper_report", json.dumps(rep, ensure_ascii=False))
    return books, rep


def hire(con):
    con.execute("INSERT OR IGNORE INTO agents (id,name,title,dept,reports_to,runtime,model_tier,status,implemented,created_at) "
                "VALUES ('radar-keeper','Контролёр радара','Radar Controller','Research','ceo','local','fast','Waiting',1,?)", (time.time(),))
    con.commit()


def main():
    con = db.init()
    hire(con)
    books, rep = check(con)
    if "--print" in sys.argv:
        print(json.dumps({"проблемы": books, "итог": rep}, ensure_ascii=False, indent=1))
        return
    from clipper import boss
    for k, p in books.items():                         # срочное (нужен владелец) — сразу, потом не чаще раза в сутки
        if p["owner"] and time.time() - p["told"] > 24 * H and boss.awake() and boss.send(con, boss.problem(p)):
            p["told"] = time.time()
    db.set_setting(con, "keeper_open", json.dumps(books, ensure_ascii=False))


if __name__ == "__main__":
    main()
