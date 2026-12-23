"""Переподключить сразу несколько каналов: какой канал выбран во вкладке — в тот слот токен и ляжет.
    python -m clipper.yt_relogin_any <port> slot1 slot2 ...   (только перечисленные слоты)"""
import subprocess
import sys
import webbrowser
from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from clipper.youtube_agent import SCOPES  # noqa: E402

TITLES = {"zxc moments": "dota1", "vice city daily": "us2", "obscura: the syndicate": "obscura",
          "chat went crazy": "en2", "gta 6 unseen": "us3", "gta 6 приколы": "ru2", "chat went crazy fun": "en"}
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
SC = SCOPES + ["https://www.googleapis.com/auth/yt-analytics.readonly"]


class Opener:
    def open(self, url, *a, **k):
        subprocess.Popen([CHROME, url])
        return True


webbrowser.register("gwchrome", None, Opener(), preferred=True)
port, need = int(sys.argv[1]), {a for a in sys.argv[2:] if not a.startswith("--")}
from googleapiclient.discovery import build  # noqa: E402
fails, stop = 0, False
while need and fails < 6 and not stop:
    print("WAIT нужны: " + ", ".join(k for k, v in TITLES.items() if v in need), flush=True)
    try:
        flow = InstalledAppFlow.from_client_secrets_file(str(ROOT / "data" / "yt_client_secret.json"), SC)
        creds = flow.run_local_server(port=port, open_browser=True, prompt="select_account consent",
                                      access_type="offline", authorization_prompt_message="", timeout_seconds=900,
                                      success_message="Готово — вкладку можно закрыть, откроется следующая.")
        left = (flow.oauth2session.token or {}).get("refresh_token_expires_in")
        if left:                                       # Google сам говорит: приложение в режиме Testing, доступ временный
            print(f"ВНИМАНИЕ Testing: доступ умрёт через {left / 86400:.1f} дн. → Google Cloud → Audience → Publish app", flush=True)
            if "--allow-testing" not in sys.argv:
                stop = True                            # этот вход сохраняем (7 дней лучше, чем ничего), дальше не мучаем владельца
        else:
            print("ДОСТУП ПОСТОЯННЫЙ (приложение опубликовано)", flush=True)
        title = build("youtube", "v3", credentials=creds, cache_discovery=False).channels() \
            .list(part="snippet", mine=True).execute()["items"][0]["snippet"]["title"]
    except Exception as e:  # noqa: BLE001
        fails += 1
        print(f"ERR {str(e)[:150]}", flush=True)
        continue
    slot = TITLES.get(title.strip().lower())
    if slot not in need:
        print(f"SKIP «{title}» — {'уже подключён' if slot else 'не наш канал'}", flush=True)
        continue
    tok = ROOT / "data" / f"yt_token_{slot}.json"
    if tok.exists():
        tok.replace(tok.with_suffix(".old"))
    tok.write_text(creds.to_json(), encoding="utf-8")
    need.discard(slot)
    print(f"OK {slot}: {title}", flush=True)
print("DONE" if not need else "STOP осталось: " + ", ".join(need), flush=True)
