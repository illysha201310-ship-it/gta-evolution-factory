"""Keeps the company running: restarts the clipper / Telegram assistant / HQ if they die.
Everything runs at BELOW-NORMAL priority so the laptop stays responsive (games, browser first).

    python -m clipper.supervisor        (RUN_CLIPPER.bat does this)
"""
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db  # noqa: E402

BELOW = 0x00004000 | 0x08000000      # BELOW_NORMAL_PRIORITY_CLASS | CREATE_NO_WINDOW
LOG = ROOT / "workspace"


def spawn(name, args):
    out = open(LOG / f"{name}.log", "a", encoding="utf-8")
    return subprocess.Popen([sys.executable] + args, cwd=ROOT, stdout=out, stderr=subprocess.STDOUT,
                            creationflags=BELOW if sys.platform == "win32" else 0,
                            env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})


GAMES = {"dota2.exe", "cs2.exe", "csgo.exe", "valorant.exe", "valorant-win64-shipping.exe", "r5apex.exe", "fortniteclient-win64-shipping.exe"}
HEAVY = ("clipper", "archivist", "hunter", "attention", "ideas_lab", "creative", "curator")   # во время игры работают только бот, отчёт и отложка


def game_running():
    try:
        import psutil
        for p in psutil.process_iter(["name"]):
            n = (p.info["name"] or "").lower()
            if n in GAMES:
                return n.replace(".exe", "")
    except Exception:
        pass
    return ""


def kill_tree(pid):
    try:
        import psutil
        parent = psutil.Process(pid)
        for ch in parent.children(recursive=True):
            ch.kill()
        parent.kill()
    except Exception:
        pass


def online():
    import socket
    try:
        socket.create_connection(("oauth2.googleapis.com", 443), 4).close()
        return True
    except OSError:
        return False


def port_busy(port=8777):
    import socket
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def main():
    procs = {}
    con = db.init()
    # orphans of a previous run (stream recorders) would lock buffer files and eat CPU
    if sys.platform == "win32":
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'live_buffer|streamlink --twitch' }"
                        " | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"], capture_output=True, creationflags=0x08000000)
    db.set_setting(con, "kill_switch", "off")
    last_clean = 0
    in_game = ""
    while True:
        if time.time() - last_clean > 600 and not in_game:
            last_clean = time.time()
            try:
                from clipper import janitor
                f = janitor.run_if_needed(8) + (janitor.prune_done()[0] if db.setting(con, "storage_policy") == "on" else 0)
                if f:
                    db.log(con, "optimizer", f"Уборщик освободил {f / 1e9:.1f} ГБ на диске (свободно {janitor.free_gb():.1f} ГБ)",
                           "pipeline-optimizer")
            except Exception:
                pass
        # 17.12.2026 владелец: оставить только то, что делает и выкладывает ролики. Вручную он ничего не выкладывает, поэтому
        # убраны TikTok-черновики, Excel-отчёт, скаут кампаний, креатор, охотник, продюсер и менеджеры каналов (их работа — в radar_keeper/boss)
        want = {"clipper": ["-m", "clipper.run"], "archivist": ["-m", "clipper.vod"], "curator": ["-m", "clipper.curator"],
                "hunter": ["-m", "clipper.vod_hunter"]}
        if (ROOT / "data" / "yt_token_en.json").exists() or (ROOT / "data" / "yt_token_ru.json").exists():
            want["youtube"] = ["-m", "clipper.youtube_agent", "run"]
        if db.setting(con, "tg_token"):
            want["assistant"] = ["-m", "clipper.tg_assistant"]
        if not port_busy() or ("hq" in procs and procs["hq"].poll() is None):
            want["hq"] = ["dashboard/server.py"]
        # ИГРОВОЙ РЕЖИМ: владелец играет (Dota 2 / CS2) — тяжёлое (захват, нарезка, whisper, скачивание, загрузки) на паузу
        gaming = game_running()
        if gaming != in_game:
            in_game = gaming
            db.set_setting(con, "game_mode", "on" if gaming else "off")
            db.log(con, "optimizer", f"Игровой режим {'ВКЛ: ' + gaming + ' — нарезка на паузе' if gaming else 'ВЫКЛ — фабрика снова режет'}",
                   "technical-architect")
        if gaming:                                     # игра: спит ВСЁ, кроме Telegram-бота (ноут не фризит)
            for name in list(want) + list(procs):
                if name == "assistant":
                    continue
                want.pop(name, None)
                p = procs.pop(name, None)
                if p is not None and p.poll() is None:
                    kill_tree(p.pid)
                    if name.endswith(("_run_ru", "_run_en", "_run_dota")) or name in ("obscura_news_run", "obscura_digest_run", "obscura_cases_run"):
                        db.set_setting(con, name, "0")      # разовую задачу прервала игра — повторить после игры
                        if name.startswith("mix_"):
                            db.set_setting(con, "kill_switch", "off")   # микс держал паузу записи и снять её уже не сможет
        else:                                          # разовые задачи: лонги 2 раза в неделю, новости OBSCURA раз в день
            for key, args, every in (("radar_keeper_run", ["-m", "clipper.radar_keeper"], 3600),
                                     ("retention_run", ["-m", "clipper.retention"], 86400),
                                     ("radar_run", ["-m", "clipper.radar"], 86400),
                                     ("obscura_cases_run", ["-m", "clipper.obscura_cases", "--n", "2", "--upload"], 86400),
                                     ("mix_run_ru", ["-m", "clipper.mix", "ru"], 86400),
                                     ("mix_run_en", ["-m", "clipper.mix", "en"], 86400),
                                     ("mix_run_dota", ["-m", "clipper.mix", "dota"], 2 * 86400),
                                     ("daily_report_run", ["-m", "clipper.daily_report", "--if-due"], 3600),
                                     ):
                job = procs.get(key)
                if (job is None or job.poll() is not None) and time.time() - float(db.setting(con, key) or 0) > every \
                        and (key == "radar_keeper_run" or online()):      # без сети задача сгорала впустую на сутки
                    db.set_setting(con, key, str(time.time()))
                    procs[key] = spawn(key, args)
        for name, args in want.items():
            if gaming and name != "assistant":
                continue
            p = procs.get(name)
            if p is None or p.poll() is not None:
                if p is not None:
                    db.log(con, "error", f"Процесс {name} упал (код {p.returncode}) — перезапускаю", "technical-architect")
                procs[name] = spawn(name, args)
        time.sleep(15)


if __name__ == "__main__":
    main()
