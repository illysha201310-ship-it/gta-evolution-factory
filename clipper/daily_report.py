"""Daily Intelligence Report — утром (после 08:00 по Берлину, раз в сутки) короткая сводка владельцу в Telegram.
Только реальные данные из базы; где данных нет — так и пишем. Запускает supervisor каждый час с --if-due.

    python -m clipper.daily_report [--if-due] [--print]
"""
import html
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db  # noqa: E402
from clipper.report_channels import ASSETS, EMPIRE  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")


def token_days():
    """{слот: сколько дней жить доступу}; None — бессрочный или нет сети; 0 — уже мёртв"""
    import urllib.error
    import urllib.parse
    import urllib.request
    out = {}
    for slot in ("dota1", "ru2", "us3", "us2", "en2", "en", "obscura"):
        f = ROOT / "data" / f"yt_token_{slot}.json"
        if not f.exists():
            out[slot] = 0
            continue
        t = json.loads(f.read_text(encoding="utf-8"))
        q = urllib.parse.urlencode({"client_id": t["client_id"], "client_secret": t["client_secret"],
                                    "refresh_token": t["refresh_token"], "grant_type": "refresh_token"}).encode()
        try:
            left = json.load(urllib.request.urlopen("https://oauth2.googleapis.com/token", q, timeout=20)).get("refresh_token_expires_in")
            out[slot] = left / 86400 if left else None
        except urllib.error.HTTPError as e:
            out[slot] = 0 if e.code == 400 else None
        except Exception:
            out[slot] = None
    return out


def build(con):
    now = time.time()
    hist = json.loads(db.setting(con, "chan_hist") or "{}")
    days = sorted(hist)
    yt_live = [e for e in EMPIRE if e[2] not in ("—",) and "СГОРЕЛ" not in e[7]]
    working = len(yt_live) + sum(1 for a in ASSETS if a[3] == "работает")
    total = len(EMPIRE) + len(ASSETS)
    pub = con.execute("SELECT agent_id, COUNT(*) FROM events WHERE kind='published' AND ts>? GROUP BY agent_id", (now - 86400,)).fetchall()
    errs = con.execute("SELECT agent_id, COUNT(*) FROM events WHERE kind='error' AND ts>? GROUP BY agent_id ORDER BY 2 DESC LIMIT 4",
                       (now - 86400,)).fetchall()
    outl = json.loads(db.setting(con, "outliers") or "[]")
    d_views = ""
    if len(days) >= 2:
        a, b = hist[days[-2]], hist[days[-1]]
        d_views = sum(b.get(s, 0) - a.get(s, 0) for s in b)
    best = max(((s, hist[days[-1]].get(s, 0) - hist[days[-2]].get(s, 0)) for s in hist[days[-1]]), key=lambda x: x[1]) if len(days) >= 2 else None
    blockers = []
    for slot, days_left in token_days().items():
        if days_left is not None and days_left < 3:
            blockers.append(f"доступ к каналу {slot} " + ("мёртв" if days_left <= 0 else f"умрёт через {days_left:.1f} дн.")
                            + " → Google Cloud: Publish app, потом python -m clipper.yt_relogin_any 8821 " + slot)
    for slot in ("en", "en2", "ru2", "us3", "us2", "dota1", "obscura"):
        if not (ROOT / "data" / f"yt_token_{slot}.json").exists() or con.execute(
                "SELECT 1 FROM events WHERE message LIKE ? AND message LIKE '%invalid_grant%' AND ts>?", (f"%({slot})%", now - 86400)).fetchone():
            blockers.append(f"доступ к каналу {slot} сгорел → Google Cloud: Publish app (почта-владелец проекта)")
    if con.execute("SELECT 1 FROM events WHERE message LIKE '%OAuth session expired%' AND ts>?", (now - 3 * 86400,)).fetchone():
        blockers.append("Claude CLI фабрики разлогинен → в PowerShell: claude login")
    blockers.append("подтверждение телефона …11/…12 (Google: «слишком много запросов» — повторить через сутки)")
    acts = []
    if outl:
        o = outl[0]
        acts.append(f"Разведка: «{o['title'][:60]}» — ×{o['score']} к базе канала ({o['views']:,} просм.) → адаптировать формат")
    acts.append("Лонг «ТОП недели» на главные каналы (Приколы / Unseen) — главный путь к 4000/8000 часам")
    acts.append("OBSCURA: 2 новости ИИ в день + Weekly → дорогая тех-реклама США")
    pub_s = ", ".join(f"{a or '?'}: {n}" for a, n in pub) or "нет"
    err_s = ", ".join(f"{a}: {n}" for a, n in errs) or "нет"
    fc = sum(e[6] for e in EMPIRE)
    lines = [f"👑 <b>Империя — утренний отчёт {datetime.now(TZ):%d.%m}</b>", "",
             f"1. Активов: <b>{total}</b> (YouTube {len(EMPIRE)}, прочие {len(ASSETS)})",
             f"2. Реально работают: <b>{working}</b>",
             f"3. Новых возможностей (разведка): <b>{len(outl)}</b>",
             f"4–5. Выложено/запланировано за сутки: {pub_s}",
             f"6. Просмотры за сутки (все каналы): <b>{d_views if d_views != '' else 'копим данные'}</b>"
             + (f" · лучший: {best[0]} +{best[1]}" if best and best[1] > 0 else ""),
             "7. Потрачено: нет данных (новых подписок не подключали)",
             "8. Заработано: 0 € факт (монетизации ещё нет; доходы с площадок не подключены)",
             f"9. Прогноз при росте: ~{fc:,} €/мес (оценка, см. «👑 Империя»)", "",
             "🎯 <b>Три действия на сегодня</b>", *[f"• {html.escape(x)}" for x in acts[:3]], "",
             "⛔ <b>Нужен ты</b>", *[f"• {html.escape(b)}" for b in blockers], "",
             f"⚠️ Ошибки за сутки: {err_s}"]
    return "\n".join(lines)


def main():
    con = db.init()
    today = datetime.now(TZ).strftime("%Y-%m-%d")
    if "--if-due" in sys.argv and (datetime.now(TZ).hour < 8 or db.setting(con, "daily_report_day") == today):
        return
    from clipper import boss
    msg = boss.morning(con)                            # человеческий отчёт; старая таблица: build(con)
    if "--print" in sys.argv:
        print(msg)
        return
    if not boss.send(con, msg):
        db.log(con, "error", "Утренний отчёт не ушёл в Telegram, повторю через час", "owner-assistant")
        return
    db.set_setting(con, "daily_report_day", today)
    db.log(con, "report", "Утренний отчёт отправлен владельцу", "ceo")


if __name__ == "__main__":
    main()
