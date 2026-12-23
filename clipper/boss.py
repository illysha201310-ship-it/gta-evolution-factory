"""ГОЛОС ФАБРИКИ: всё, что владелец читает в Telegram, пишется здесь. Простыми словами, сначала результат.

Правила: одно утреннее сообщение в день; отдельно пишем, только если нужен владелец или ролик залетел. Без номеров клипов,
имён модулей и слотов. Чего не знаем, так и говорим. Остальные агенты пишут в заметки (note), их видно по кнопке «Подробнее».

    python -m clipper.boss            показать утренний отчёт, ничего не отправляя
"""
import html
import json
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db  # noqa: E402
from clipper import radar_keeper as rk  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
MONTHS = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()
BUTTONS = ["Как дела?", "Что выйдет?", "Что нужно от меня?", "Подробнее"]
KEYBOARD = json.dumps({"keyboard": [[{"text": b} for b in BUTTONS[:2]], [{"text": b} for b in BUTTONS[2:]]], "resize_keyboard": True}, ensure_ascii=False)
NEED = 8                                               # роликов в каждой половине, прежде чем делать вывод


def awake():
    return 8 <= datetime.now(TZ).hour < 24


def send(con, text):
    from clipper.tg_assistant import call
    tok, chat = db.setting(con, "tg_token"), db.setting(con, "tg_chat_id")
    if not (tok and chat):
        return False
    try:
        return call(tok, "sendMessage", {"chat_id": chat, "text": text[:4000], "parse_mode": "HTML", "disable_web_page_preview": "true",
                                         "reply_markup": KEYBOARD}).get("ok", False)
    except Exception:  # noqa: BLE001
        return False


def note(con, text):
    """сообщение агента, которое не стоит уведомления: ложится в «Подробнее»"""
    notes = [n for n in rk.load(con, "boss_notes", "[]") if time.time() - n["ts"] < 3 * 86400]
    notes.append({"ts": time.time(), "text": re.sub(r"<[^>]+>", "", text)[:500]})
    db.set_setting(con, "boss_notes", json.dumps(notes[-30:], ensure_ascii=False))
    return True


def num(n):
    return f"{int(n):,}".replace(",", " ")


def word(n, one, few, many):
    n = abs(int(n)) % 100
    return many if 10 < n < 20 else one if n % 10 == 1 else few if 1 < n % 10 < 5 else many


def clean(t):
    return html.escape(re.sub(r"\s*#shorts\b", "", t or "", flags=re.I).strip()[:80], quote=False)


def when(t):
    d, now = datetime.fromtimestamp(t, TZ), datetime.now(TZ)
    days = (d.date() - now.date()).days
    return ("сегодня" if days == 0 else "завтра" if days == 1 else f"{d.day} {MONTHS[d.month - 1]}") + f" в {d:%H:%M}"


def problem(p):
    days = int((time.time() - p["since"]) / 86400)
    late = f" Это уже {days + 1}-й день." if days else ""
    return f"<b>{html.escape(p['text'])}.</b>{late}\n{html.escape(p['act'])}"


def views_part(rep):
    if rep.get("gain") is None:
        return ["Просмотры за сутки покажу завтра: начал считать заново."]
    out = [f"За сутки <b>{num(rep['gain'])}</b> {word(rep['gain'], 'просмотр', 'просмотра', 'просмотров')}."]
    if rep.get("top"):
        v, s, t = rep["top"][0]
        out.append(f"Больше всего дал ролик «{clean(t)}» на {rk.NAMES[s]}: {num(v)}.")
    return out


def plan_part(con, hours=24):
    soon = [x for x in rk.schedule(con) if x[0] < time.time() + hours * 3600]
    if not soon:
        return ["В ближайшие сутки ничего не выйдет."]
    n = len(soon)
    return [f"За ближайшие сутки {word(n, 'выйдет', 'выйдут', 'выйдет')} <b>{n}</b> {word(n, 'ролик', 'ролика', 'роликов')}. "
            f"Первый {when(soon[0][0])}, {rk.NAMES[soon[0][1]]}."]


def test_part(rep):
    ab = rep.get("ab") or {}
    a, b = ab.get("peak", 0), ab.get("plain", 0)
    if min(a, b) < NEED:
        return [f"Проверяем новое начало: ролик открывается самым громким моментом. Посчитал {a} таких и {b} обычных, для вывода нужно по {NEED}."]
    pm, om = ab["peak_med"], ab["plain_med"]
    verdict = "новое начало лучше, пора оставить его везде" if pm > om * 1.15 else "новое начало хуже, пора убрать" if pm < om * 0.87 else "разницы почти нет"
    return [f"Проверка нового начала: {num(pm)} против {num(om)} просмотров у обычного ролика. Вывод: {verdict}."]


def fresh(con):
    """книга проблем и цифры; если контролёр давно не заходил (шла игра), говорим об этом"""
    rep = rk.load(con, "keeper_report", "{}")
    if time.time() - rep.get("ts", 0) > 300:           # спросили сейчас: отвечаем про сейчас, а не про прошлый час
        try:
            rk.check(con)
            rep = rk.load(con, "keeper_report", "{}")
        except Exception:  # noqa: BLE001              нет сети: отдаём последнее известное
            pass
    return rk.load(con, "keeper_open", "{}"), rep, time.time() - rep.get("ts", 0) > 3 * 3600


def morning(con):
    books, rep = rk.check(con)
    d = datetime.now(TZ)
    mine, his = [p for p in books.values() if not p["owner"]], [p for p in books.values() if p["owner"]]
    L = [f"<b>Доброе утро! {d.day} {MONTHS[d.month - 1]}</b>", "", " ".join(views_part(rep)), "", *plan_part(con)]
    if mine:
        L += ["", "<b>Чиню сам</b>"] + [f"• {html.escape(p['text'])}. {html.escape(p['act'])}" for p in mine]
    L += ["", *test_part(rep), ""]
    L += ["<b>Нужно от тебя</b>"] + [problem(p) for p in his] if his else ["От тебя сегодня ничего не нужно."]
    return "\n".join(L)


def status(con):
    books, rep, old = fresh(con)
    from clipper.supervisor import game_running
    L = ["Ты в игре, поэтому фабрика на паузе. Продолжит сама, когда закроешь игру." if game_running() else "Фабрика работает."]
    L += [" ".join(views_part(rep)), *plan_part(con)]
    mine, his = [p for p in books.values() if not p["owner"]], [p for p in books.values() if p["owner"]]
    if mine:
        L += ["", "<b>Чиню сам, от тебя ничего не нужно</b>"] + [f"• {html.escape(p['text'])}. {html.escape(p['act'])}" for p in mine]
    if his:
        L += ["", "<b>Нужен ты</b>"] + [problem(p) for p in his]
    if not books:
        L += ["", "Проблем не вижу."]
    if old and rep:
        L += ["", f"Цифры на {datetime.fromtimestamp(rep['ts'], TZ):%H:%M, %d.%m}."]
    return "\n".join(L)


def upcoming(con):
    rows = rk.schedule(con)[:12]
    if not rows:
        return "В отложке пусто. Ролики появятся, когда фабрика соберёт новые."
    return "<b>Выйдут сами</b>\n" + "\n".join(f"• {when(t)}, {rk.NAMES[s]}" + (f": «{clean(n)}»" if n else "") for t, s, n in rows)


def needed(con):
    his = [p for p in fresh(con)[0].values() if p["owner"]]
    return "\n\n".join(map(problem, his)) if his else "Сейчас ничего. Если что-то понадобится, напишу сам."


def details(con):
    rep = rk.load(con, "keeper_report", "{}")
    L = ["<b>Каналы</b>"]
    for s, name in rk.NAMES.items():
        import statistics
        v = [x["views"] for x in rk.load(con, f"yt_stats_{s}", "[]") if x.get("status") == "public"]
        if v:
            L.append(f"• {name}: обычно {num(statistics.median(v))}, лучший {num(max(v))}")
    L += ["", *test_part(rep)]
    rules = rk.load(con, "radar_rules", "{}")
    hot = [f"• {n}: {html.escape('; '.join(map(str, rules[g]['topics'][:3])), quote=False)}" for g, n in
           (("ru_stream", "русские стримеры"), ("en_stream", "американские стримеры"), ("dota", "Dota"), ("obscura", "реальные кадры")) if rules.get(g, {}).get("topics")]
    if hot:
        L += ["", "<b>Радар: что сейчас смотрят</b>", *hot]
    notes = rk.load(con, "boss_notes", "[]")[-4:]
    if notes:
        L += ["", "<b>Заметки сотрудников</b>"] + ["• " + html.escape(n["text"][:280]) for n in notes]
    return "\n".join(L)


ANSWERS = {"Как дела?": status, "Что выйдет?": upcoming, "Что нужно от меня?": needed, "Подробнее": details, "/status": status, "/plan": upcoming}


if __name__ == "__main__":
    c = db.init()
    for title, f in (("УТРО", morning), ("КАК ДЕЛА", status), ("ЧТО ВЫЙДЕТ", upcoming), ("ЧТО НУЖНО", needed), ("ПОДРОБНЕЕ", details)):
        print(f"--- {title}\n{f(c)}\n")
