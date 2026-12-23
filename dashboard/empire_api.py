"""Живой офис: 12 агентов с настоящим состоянием. Ничего не выдумываем: «работает» = идёт процесс и есть свежее событие в базе.
Имя файла и маршруты прежние (/api/empire, /api/chat), чтобы сервер подхватил без правок."""
import json
import re
import statistics
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
H = 3600
# id: (кусок командной строки постоянного процесса | None, {ключ задачи: (кусок команды, период ч, подпись кнопки)}, чьи события считаем его)
STAFF = {
    "owner-assistant": ("clipper.tg_assistant", {}, ("ceo",)),
    "market-analyst": (None, {"radar_run": ("clipper.radar", 24, "Изучить рынок сейчас")}, ()),
    "radar-keeper": (None, {"radar_keeper_run": ("clipper.radar_keeper", 1, "Проверить каналы сейчас")}, ()),
    "stream-watcher": ("clipper.run", {}, ("chat-analyst",)),
    "archivist": ("clipper.vod", {}, ()),
    "clip-editor": ("clipper.run", {}, ()),
    "mixer": (None, {"mix_run_ru": ("clipper.mix ru", 24, "Собрать микс: GTA RU"), "mix_run_en": ("clipper.mix en", 24, "Собрать микс: GTA EN"),
                     "mix_run_dota": ("clipper.mix dota", 48, "Собрать микс: Dota")}, ()),
    "mgr-obscura": (None, {"obscura_cases_run": ("clipper.obscura_cases", 24, "Найти новое дело")}, ()),
    "tiktok-head": ("clipper.curator", {}, ("copywriter", "originality")),
    "clip-qa": ("clipper.curator", {}, ()),
    "youtube-agent": ("clipper.youtube_agent", {}, ()),
    "pipeline-optimizer": ("clipper.supervisor", {}, ("technical-architect",)),
}
WHAT = {"owner-assistant": "Говорит с тобой в Telegram: утренний отчёт и ответы на вопросы.",
        "market-analyst": "Раз в день смотрит, какие чужие Shorts взлетели, и переписывает правила для остальных.",
        "radar-keeper": "Каждый час проверяет: живы ли доступы, не пусто ли в отложке. Сам заказывает ролики.",
        "stream-watcher": "Слушает чаты стримеров и записывает эфир, когда чат взрывается.",
        "archivist": "Достаёт сильные моменты из записей эфиров и лучших клипов Twitch.",
        "clip-editor": "Режет, ставит камеру сверху, делает надпись и субтитры.",
        "mixer": "Склеивает 2–4 сильных момента одного стримера в ролик до минуты.",
        "mgr-obscura": "Собирает короткие расследования из официальных кадров ведомств США.",
        "tiktok-head": "Выбирает лучшие клипы для каждого канала и пишет названия.",
        "clip-qa": "Смотрит готовый ролик кадр за кадром: казино, нагота, брак, непонятный сюжет.",
        "youtube-agent": "Загружает на 7 каналов и ставит время выхода.",
        "pipeline-optimizer": "Чистит диск, следит за нагрузкой и будит упавших."}
CHAN = (("dota1", "ZXC Moments"), ("ru2", "GTA 6 Приколы"), ("us3", "GTA 6 Unseen"), ("us2", "Vice City Daily"),
        ("en2", "Chat Went Crazy"), ("en", "Chat Went Crazy fun"), ("obscura", "OBSCURA"))
_PS = [0, []]


def _procs():
    if time.time() - _PS[0] > 8:
        import psutil
        out = []
        for p in psutil.process_iter(["name", "cmdline"]):
            if (p.info["name"] or "").lower().startswith("python"):
                out.append(" ".join(p.info["cmdline"] or []) + " ")
        _PS[:] = [time.time(), out]
    return _PS[1]


def _on(piece):
    return any(f"-m {piece} " in c for c in _procs())


def _owner(agent, msg):
    """чьё это событие в новом штате"""
    if agent == "clip-editor" and msg.startswith("Микс"):
        return "mixer"
    if agent == "youtube-agent" and ("не выложен" in msg or "снят с GTA" in msg):
        return "clip-qa"
    return next((k for k, v in STAFF.items() if agent == k or agent in v[2]), None)


def _plain(msg):
    """строка журнала по-человечески"""
    if re.search(r"Max retries|getaddrinfo|NameResolution|timed out|Connection", msg):
        m = re.match(r"([^:]{3,40}):", msg)
        return (m.group(1) + ": " if m else "") + "не было интернета, повторит сам"
    msg = re.sub(r"^(YouTube-агент|Контролёр радара|Охотник|Уборщик|Турбо|Энергосбережение):\s*", "", msg)
    msg = re.sub(r"\s*→\s*exports\S*", "", msg).replace("\n", " ").strip()
    return (msg[:1].upper() + msg[1:])[:190]


def empire(con):
    from company import db
    now = time.time()
    day0 = time.mktime(time.localtime(now)[:3] + (0, 0, 0, 0, 0, -1))
    ids = [k for k in STAFF] + [a for v in STAFF.values() for a in v[2]]
    rows = con.execute(f"SELECT id,ts,agent_id,kind,message FROM events WHERE ts>? AND kind NOT IN ('hire','file') AND agent_id IN "
                       f"({','.join('?' * len(ids))}) ORDER BY id DESC LIMIT 6000", (now - 7 * 86400, *ids)).fetchall()
    log, n1, n7 = {k: [] for k in STAFF}, {}, {}
    for i, ts, a, kind, msg in rows:
        k = _owner(a, msg or "")
        if not k:
            continue
        n7[k] = n7.get(k, 0) + 1
        n1[k] = n1.get(k, 0) + (ts >= day0)
        t = _plain(msg or "")
        if len(log[k]) < 12 and not (log[k] and log[k][-1]["text"] == t):
            log[k].append({"id": i, "ts": ts, "kind": kind, "text": t})
    game = db.setting(con, "game_mode") == "on"
    names = {r[0]: (r[1], r[2]) for r in con.execute("SELECT id,name,title FROM agents")}
    crew = []
    for k, (proc, jobs, _) in STAFF.items():
        run = [label for key, (piece, every, label) in jobs.items() if _on(piece)]
        alive = bool(run) or bool(proc and _on(proc))
        last = log[k][0] if log[k] else None
        fresh = bool(last and now - last["ts"] < 600 and last["kind"] != "error")
        nxt = None
        if jobs and not run:
            nxt = min(float(db.setting(con, key) or 0) + every * H for key, (_, every, _) in jobs.items())
        st = "work" if run or (alive and fresh) else "sleep" if game and not alive else "ready" if alive or jobs else "down"
        crew.append({"id": k, "name": names.get(k, (k, ""))[0], "title": names.get(k, ("", k))[1], "what": WHAT[k], "status": st,
                     "running": run, "next": nxt, "today": n1.get(k, 0), "week": n7.get(k, 0), "log": log[k],
                     "jobs": [{"key": key, "label": v[2], "on": _on(v[0])} for key, v in jobs.items()]})
    from clipper import radar_keeper
    plan = {}
    for ts, slot, name in radar_keeper.schedule(con):
        if ts > now:
            plan.setdefault(slot, []).append({"ts": ts, "title": re.sub(r"\s*#\w+", "", name or "").strip()})
    chans = []
    for slot, name in CHAN:
        vids = [v for v in json.loads(db.setting(con, f"yt_stats_{slot}") or "[]") if v.get("status") == "public"]
        views = [v["views"] for v in vids]
        best = max(vids, key=lambda v: v["views"], default=None)
        chans.append({"slot": slot, "name": name, "next": sorted(plan.get(slot, []), key=lambda x: x["ts"]),
                      "videos": len(vids), "views": sum(views), "median": int(statistics.median(views)) if views else 0,
                      "last": [v["views"] for v in sorted(vids, key=lambda v: v["at"])[-12:]],
                      "best": {"title": best["title"], "views": best["views"], "id": best["id"]} if best else None})
    by = dict(con.execute("SELECT kind,COUNT(*) FROM events WHERE ts>=? GROUP BY kind", (day0,)).fetchall())
    return {"now": now, "crew": crew, "channels": chans, "game": game, "paused": db.setting(con, "kill_switch") == "on" and not any(_on(f"clipper.mix {k}") for k in ("ru", "en", "dota")),
            "day": {"cut": by.get("clip_ready", 0), "passed": by.get("clip_approved", 0), "sent": by.get("published", 0)}}


def chat(con, text):
    """команды офиса: «run <ключ задачи>» и «ask status|upcoming|needed»"""
    from company import db
    cmd, _, arg = (text or "").strip().partition(" ")
    if cmd == "run":
        job = next((v[1][arg] for v in STAFF.values() if arg in v[1]), None)
        if not job:
            return {"ok": False, "answer": "Такой задачи нет."}
        if db.setting(con, "game_mode") == "on":
            return {"ok": False, "answer": "Идёт игра, ноутбук занят. Запущу, когда выйдешь из игры."} if not db.set_setting(con, arg, "0") else {}
        if _on(job[0]):
            return {"ok": True, "answer": "Уже делаю."}
        db.set_setting(con, arg, "0")                  # супервизор смотрит раз в 15 секунд
        return {"ok": True, "answer": "Принял. Начну в течение 15 секунд."}
    if cmd == "ask" and arg in ("status", "upcoming", "needed"):
        from clipper import boss
        return {"ok": True, "answer": re.sub(r"<[^>]+>", "", getattr(boss, arg)(con) or "")}
    return {"ok": False, "answer": "Не понял команду."}
