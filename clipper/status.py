"""Вся фабрика одной командой, коротко (для нового чата Claude: читать это вместо раскопок).
    python -m clipper.status
"""
import json
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import clipper  # noqa: E402,F401
from company import db  # noqa: E402

NAMES = {"dota1": "ZXC Moments", "ru2": "GTA 6 Приколы", "us3": "GTA 6 Unseen", "us2": "Vice City Daily", "en2": "Chat Went Crazy",
         "en": "Chat Went Crazy fun", "obscura": "OBSCURA"}


def main():
    from clipper.daily_report import token_days
    from clipper.supervisor import game_running
    con = db.init()
    g = lambda k, d: json.loads(db.setting(con, k) or d)
    f = lambda t: datetime.fromtimestamp(t).strftime("%d.%m %H:%M")
    now = time.time()
    print(f"ФАБРИКА {datetime.now():%d.%m.%Y %H:%M} · игра: {game_running() or 'нет'} (в игре всё спит) · пауза захвата: {db.setting(con, 'kill_switch') or 'off'}")
    days = token_days()
    for s, name in NAMES.items():
        pub = [v for v in g(f"yt_stats_{s}", "[]") if v.get("status") == "public"]
        vs = [v["views"] for v in pub]
        if s == "obscura":
            meta = [m["uploaded"]["at"] for m in g("obscura_shorts", "[]") if m.get("uploaded")]
            ahead = sorted(t for t in (datetime.fromisoformat(a.replace("Z", "+00:00")).timestamp() for a in meta) if t > now)
        else:
            ahead = sorted(t for t in g(f"yt_sched_{s}", "[]") if t > now)
        d = days.get(s)
        acc = "доступ постоянный/нет сети" if d is None else "ДОСТУП МЁРТВ" if d <= 0 else f"доступ ещё {d:.1f} дн."
        best = max(pub, key=lambda v: v["views"]) if pub else {"views": 0, "title": ""}
        print(f"{s:8}{name:20} {acc:26} отложка {len(ahead)}: {', '.join(map(f, ahead[:4])) or 'ПУСТО'} | роликов {len(vs)}, "
              f"медиана {int(statistics.median(vs)) if vs else 0}, лучший {best['views']} «{best['title'][:45]}»")
    base = ROOT / "ВЫЛОЖИТЬ"
    print("ОЧЕРЕДИ:", "; ".join(f"{d.name}: {n}" for d in sorted(base.iterdir()) if d.is_dir() and (n := len(list(d.glob('*.mp4'))))))
    jobs = ("radar_run", "obscura_cases_run", "obscura_news_run", "mix_run_ru", "mix_run_en", "mix_run_dota", "daily_report_run")
    print("ЗАДАЧИ (последний старт):", "; ".join(f"{j[:-4] if j.endswith('_run') else j} {f(float(db.setting(con, j)))}" if float(db.setting(con, j) or 0) > 1
                                                else f"{j} ждёт" for j in jobs))
    for n, t in (("ОШИБКИ", "error"), ("СДЕЛАНО", "published")):
        rows = con.execute("SELECT agent_id, substr(message,1,95), COUNT(*), MAX(ts) FROM events WHERE kind=? AND ts>? GROUP BY agent_id, substr(message,1,38) "
                           "ORDER BY MAX(ts) DESC LIMIT 6", (t, now - 86400)).fetchall()
        print(f"{n} за сутки:", *(f"\n  {f(r[3])} ×{r[2]} {r[0]}: {r[1]}" for r in rows) if rows else (" нет",))


if __name__ == "__main__":
    main()
