"""Переподключить канал YouTube (новый токен) с проверкой, что выбран ПРАВИЛЬНЫЙ канал.
    python -m clipper.yt_relogin <slot> <port> "<ожидаемое название канала>"
Вход — через выбор аккаунта Google (без authuser). Если выбран не тот канал — токен не сохраняется."""
import subprocess
import sys
import webbrowser
from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from clipper.youtube_agent import SCOPES  # noqa: E402

slot, port, expect = sys.argv[1], int(sys.argv[2]), (sys.argv[3] if len(sys.argv) > 3 else "")
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
SC = SCOPES + ["https://www.googleapis.com/auth/yt-analytics.readonly"]   # + аналитика: CTR, удержание


class Opener:
    def open(self, url, *a, **k):
        subprocess.Popen([CHROME, url])
        return True


webbrowser.register("gwchrome", None, Opener(), preferred=True)
flow = InstalledAppFlow.from_client_secrets_file(str(ROOT / "data" / "yt_client_secret.json"), SC)
creds = flow.run_local_server(port=port, open_browser=True, prompt="select_account consent", access_type="offline",
                              authorization_prompt_message="", success_message="Готово — вкладку можно закрыть.")
from googleapiclient.discovery import build  # noqa: E402
title = build("youtube", "v3", credentials=creds, cache_discovery=False).channels().list(part="snippet", mine=True) \
    .execute()["items"][0]["snippet"]["title"]
if expect and expect.strip().lower() != title.strip().lower():
    print(f"WRONG {slot}: выбран «{title}», нужен «{expect}» — токен НЕ сохранён")
    sys.exit(2)
tok = ROOT / "data" / f"yt_token_{slot}.json"
if tok.exists():
    tok.replace(tok.with_suffix(".old"))
tok.write_text(creds.to_json(), encoding="utf-8")
print(f"OK {slot}: {title}")
