"""Owner Assistant in Telegram: brings the owner everything «на ложечке».

  * every approved clip arrives as a video with the ready caption (just forward / upload);
  * a digest every 3 hours: who is live, clips made, campaigns, what the owner must do;
  * commands: /status /money /pause /resume /help.

Setup (once): create a bot with @BotFather, then
    python -m clipper.tg_assistant --token 123:ABC
and send the bot:  /start <pair code printed here>.   After that just run  python -m clipper.tg_assistant
Only the paired chat is ever answered.
"""
import argparse
import json
import random
import sys
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db  # noqa: E402

API = "https://api.telegram.org/bot{}/{}"

# ---- network route to Telegram -----------------------------------------------------------------------------------
# Measured 19.11: uploads to 149.154.166.110 (what DNS returns) crawl at ~10 KB/s, to 149.154.167.220 at ~430 KB/s —
# a bad route on this line, not a Telegram limit. Same host name, same TLS certificate; we only pick the fast address.
import socket  # noqa: E402

TG_IPS = ["149.154.167.220", "149.154.167.99", "149.154.166.110", "149.154.167.50", "149.154.175.50"]
_orig_gai = socket.getaddrinfo
_route = {"ip": None, "at": 0}


def _probe(ip, token, size=120_000):
    """Upload speed (bytes/s) to one Telegram address: POST getMe with a dummy multipart field (nothing is sent to chats)."""
    import http.client
    import ssl
    boundary = uuid.uuid4().hex
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"pad\"\r\n\r\n").encode() + b"0" * size + \
        f"\r\n--{boundary}--\r\n".encode()
    t0 = time.time()
    try:
        raw = socket.create_connection((ip, 443), timeout=8)
        ctx = ssl.create_default_context()
        s = ctx.wrap_socket(raw, server_hostname="api.telegram.org")
        c = http.client.HTTPSConnection("api.telegram.org", timeout=20)
        c.sock = s
        c.request("POST", f"/bot{token}/getMe", body, {"Content-Type": f"multipart/form-data; boundary={boundary}"})
        ok = c.getresponse().status == 200
        c.close()
        return size / max(0.01, time.time() - t0) if ok else 0
    except Exception:
        return 0


def pick_route(token, force=False):
    """Choose the fastest Telegram address (re-checked every 30 min) and make api.telegram.org resolve to it."""
    if not force and _route["ip"] and time.time() - _route["at"] < 1800:
        return _route["ip"]
    speeds = {ip: _probe(ip, token) for ip in TG_IPS}
    best = max(speeds, key=speeds.get)
    _route.update(ip=best if speeds[best] > 0 else None, at=time.time(), speeds=speeds)
    try:
        _c = db.connect()
        db.set_setting(_c, "tg_route", json.dumps({k: round(v / 1024) for k, v in speeds.items()} | {"best": best}))
        _c.close()
    except Exception:
        pass
    return _route["ip"]


def _gai(host, *a, **k):
    if host == "api.telegram.org" and _route["ip"]:
        return _orig_gai(_route["ip"], *a, **k)
    return _orig_gai(host, *a, **k)


socket.getaddrinfo = _gai


def call(token, method, data=None, files=None, timeout=60):
    if files or not _route["ip"]:
        pick_route(token)
    url = API.format(token, method)
    if files:
        boundary = uuid.uuid4().hex
        body = b""
        for k, v in (data or {}).items():
            body += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
        for k, path in files.items():
            fname = "clip_" + uuid.uuid4().hex[:6] + Path(path).suffix     # ASCII name: emoji/Cyrillic in headers can break
            body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"; filename=\"{fname}\"\r\n"
                     f"Content-Type: video/mp4\r\n\r\n").encode() + Path(path).read_bytes() + b"\r\n"
        body += f"--{boundary}--\r\n".encode()
        req = urllib.request.Request(url, body, {"Content-Type": f"multipart/form-data; boundary={boundary}"})
    else:
        req = urllib.request.Request(url, urllib.parse.urlencode(data or {}).encode())
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def digest(con):
    st = json.loads(db.setting(con, "clipper_state") or "{}")
    live = [c["name"] for c in st.get("channels", []) if c.get("live")]
    rec = [c["name"] for c in st.get("channels", []) if c.get("capturing")]
    since = time.time() - 3 * 3600
    q = lambda sql: con.execute(sql, (since,)).fetchone()[0]
    made = q("SELECT COUNT(*) FROM clips WHERE created_at>?")
    ok = q("SELECT COUNT(*) FROM clips WHERE decided_at>? AND status='approved'")
    rej = q("SELECT COUNT(*) FROM clips WHERE decided_at>? AND status='rejected'")
    waiting = con.execute("SELECT COUNT(*) FROM clips WHERE status='approved'").fetchone()[0]
    conf = json.loads((ROOT / "clipper" / "config.json").read_text(encoding="utf-8"))
    camps = "\n".join(f"• {c['name']} — {c['payout']}" for c in conf.get("campaigns", []) if c.get("active"))
    alive = st and time.time() - st.get("ts", 0) < 60
    return (f"📊 Сводка за 3 часа\n"
            f"Клиппер: {'🟢 работает' if alive else '🔴 НЕ РАБОТАЕТ — запусти RUN_CLIPPER.bat'}\n"
            f"В эфире: {', '.join(live) or 'никого'}\nПишу видео: {', '.join(rec) or '—'}\n"
            f"Клипов сделано: {made} · одобрено QC: {ok} · отбраковано: {rej}\n"
            f"Готовы к заливке и ещё не отмечены опубликованными: {waiting}\n\n💰 Платные кампании:\n{camps}\n\n"
            f"Что нужно от тебя: залить присланные клипы (RU — с пометкой «Платная реклама»), "
            f"ссылки на посты кампаний сдать в Content Rewards.")






LABEL = {"tg_group_ru": "🇷🇺 РУ TikTok", "tg_group_ru_yt": "🇷🇺 РУ YouTube Shorts",
         "tg_group_us_tt": "🇺🇸 ШТАТЫ TikTok", "tg_group_us_yt": "🇺🇸 ШТАТЫ YouTube Shorts"}


def folder_slot(folder):
    ru, yt = "RU" in folder, "Shorts" in folder
    return ("tg_group_ru_yt" if yt else "tg_group_ru") if ru else ("tg_group_us_yt" if yt else "tg_group_us_tt")


class quiet_net:
    """Upload is ~1 Mbit/s and the ACKs of a 16 Mbit/s download eat it all -> Telegram uploads time out.
    While a video uploads, FREEZE the downloaders (stream recorders, VOD hunter) for ~1 min, then resume."""
    def __enter__(self):
        self.ps = []
        try:
            _c = db.connect()
            db.set_setting(_c, "net_quiet_until", str(time.time() + 330))   # tell «Турбо» this is not a slow line
            _c.close()
        except Exception:
            pass
        try:
            import psutil
            for p in psutil.process_iter(["cmdline"]):
                cl = " ".join(p.info.get("cmdline") or [])
                if (p.name() or "").lower() not in ("python.exe", "ffmpeg.exe", "python"):
                    continue
                if ("streamlink" in cl and "--stdout" in cl) or "yt_dlp" in cl or ("ffmpeg" in cl and "http" in cl):
                    try:
                        p.suspend()
                        self.ps.append(p)
                    except Exception:
                        pass
            time.sleep(2)
        except ImportError:
            pass
        return self

    def __exit__(self, *a):
        try:
            _c = db.connect()
            db.set_setting(_c, "net_quiet_until", str(time.time() + 60))
            _c.close()
        except Exception:
            pass
        for p in self.ps:
            try:
                p.resume()
            except Exception:
                pass


def tg_video(path):
    """Telegram bots can upload max 50 MB. Bigger clips get a compressed copy for Telegram only
    (the file in ВЫЛОЖИТЬ keeps full quality)."""
    import subprocess
    path = Path(path)
    if path.stat().st_size < 49e6:          # Bot API limit is 50 MB: send the original, full quality
        return path
    out = ROOT / "media" / "tg_tmp" / (path.parent.name + "_" + path.stem[-12:] + "_hq.mp4")
    out.parent.mkdir(parents=True, exist_ok=True)
    if not out.exists():
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                                   capture_output=True, text=True).stdout.strip() or 60)
        br = max(2500, int(44 * 8000 / dur) - 192)      # ~44 MB, still 1080p
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-c:v", "h264_nvenc", "-preset", "p7",
                        "-b:v", f"{br}k", "-maxrate",
                        f"{br}k", "-bufsize", f"{br * 2}k", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(out)])
    return out


def compact_caption(pack):
    """Only what the employee needs, so it fits Telegram's 1024-char video caption (no separate text messages):
    the copy-paste description, the pinned comment and the paid-campaign link."""
    import re as _re
    def sec(name):
        m = _re.search(r"━━ " + name + r"[^\n]*━━\n(.*?)(?:\n\n━━|\Z)", pack, _re.S)
        return m.group(1).strip() if m else ""
    desc = sec("ПОДПИСЬ / ОПИСАНИЕ")
    desc = _re.sub(r"\n*⚠[^\n]*", "", desc).strip()            # the ad note goes into one short line below
    comment = sec("ПЕРВЫЙ КОММЕНТАРИЙ")
    camp = _re.search(r"(https://contentrewards\.com/\S+)", pack)
    out = f"📝 {desc}\n\n💬 Коммент (закрепить): {comment}"
    if "Playerok" in pack:
        out += "\n⚠ Включить «Реклама бренда / Платная реклама»"
    if camp:
        out += f"\n💰 Ссылку на пост сдать: {camp.group(1)}"
    if "TikTok" in pack[:200]:
        # licensed trending sound from TikTok's own library (never baked into the file: copyright)
        out += ("\n🎵 Звук: «Добавить звук» → «Тренды» → топ-1, громкость звука 1–3%, оригинал 100%"
                "\n⚙️ Все · комменты/дуэты/стежки вкл · «создано ИИ» выкл")
    return out[:1000]


def mark_posted(con, clip_id, folder):
    """Owner hearted the video in Telegram = it is posted: mark published, move files to «✅ ВЫЛОЖЕНО»."""
    base = ROOT / "ВЫЛОЖИТЬ"
    done = base / "✅ ВЫЛОЖЕНО — перетащи сюда"
    done.mkdir(parents=True, exist_ok=True)
    for f in (base / folder).glob(f"*#{clip_id}.*"):
        try:
            f.replace(done / f"{folder.split('—')[0].strip()} {folder.split('—')[-1].strip()} — {f.name}")
        except OSError:
            pass
    db.update(con, "clips", clip_id, status="published", decided_at=db.now())
    db.log(con, "published", f"Клип #{clip_id} выложен владельцем ({folder}) — отмечено ❤️ в Telegram", "owner-assistant")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--token")
    a = ap.parse_args()
    con = db.init()
    if a.token:
        db.set_setting(con, "tg_token", a.token.strip())
        code = str(random.randint(100000, 999999))
        db.set_setting(con, "tg_pair_code", code)
        print(f"Токен сохранён. Отправь своему боту в Telegram:  /start {code}")
    token = db.setting(con, "tg_token")
    if not token:
        sys.exit("Нет токена: python -m clipper.tg_assistant --token <токен от @BotFather>")
    while True:                                        # нет сети при включении ноутбука: ждём, а не падаем
        try:
            me = call(token, "getMe")["result"]["username"]
            break
        except Exception:
            time.sleep(15)
    print(f"Ассистент @{me} запущен")
    offset, last_digest = 0, time.time()
    sent = set(json.loads(db.setting(con, "tg_sent") or "[]"))
    while True:
        chat = db.setting(con, "tg_chat_id")
        try:
            upd = call(token, "getUpdates", {"offset": offset, "timeout": 25, "allowed_updates": json.dumps(
                ["message", "my_chat_member", "message_reaction"])}, timeout=40).get("result", [])
        except Exception:
            time.sleep(5)
            continue
        for u in upd:
            offset = u["update_id"] + 1
            owner_ = (db.setting(con, "tg_owner_username") or "").lower().lstrip("@")
            for ev in (u.get("my_chat_member"), u.get("message")):
                if not ev:
                    continue
                gch = ev.get("chat", {})
                who = (ev.get("from", {}).get("username") or "").lower()
                if gch.get("type") in ("group", "supergroup") and who == owner_:
                    title = (gch.get("title") or "").lower()
                    is_ru = any(w in f" {title}" for w in ("ру", "рус", "росс", " ru"))
                    is_yt = any(w in title for w in ("short", "ютуб", "youtube", "шортс"))
                    is_tt = any(w in f" {title}" for w in ("tik", "тик", " tt"))
                    slot = ("tg_group_ru_yt" if is_yt else "tg_group_ru") if is_ru else \
                        "tg_group_us_yt" if is_yt else "tg_group_us_tt" if is_tt else None
                    if slot and db.setting(con, slot) != str(gch["id"]):
                        db.set_setting(con, slot, str(gch["id"]))
                        what = LABEL[slot]
                        db.log(con, "assistant", f"Ассистент привязал группу «{gch.get('title')}» → {what}", "owner-assistant")
                        try:
                            call(token, "sendMessage", {"chat_id": gch["id"], "text": f"✅ Сюда буду присылать только: {what}.\n"
                                 "Выложил ролик — поставь ❤️ на сообщение с ним, я отмечу его как выложенный."})
                        except Exception:
                            pass
            mr = u.get("message_reaction")
            if mr and (mr.get("user", {}).get("username") or "").lower() == owner_:
                hearts = {"❤", "❤️", "❤‍🔥", "💘", "😍", "🥰", "👍", "🔥"}
                if any(r.get("emoji") in hearts for r in mr.get("new_reaction", [])):
                    mkey = f"{mr['chat']['id']}:{mr['message_id']}"
                    msgmap = json.loads(db.setting(con, "tg_msgmap") or "{}")
                    if mkey in msgmap:
                        clip_id, folder = msgmap[mkey]
                        mark_posted(con, clip_id, folder)
                        try:
                            call(token, "sendMessage", {"chat_id": mr["chat"]["id"], "reply_to_message_id": mr["message_id"],
                                 "text": f"✅ #{clip_id} отмечен: выложен ({folder}). Больше его не пришлю."})
                        except Exception:
                            pass
            m = u.get("message") or {}
            cid, text = str(m.get("chat", {}).get("id", "")), (m.get("text") or "").strip()
            uname = (m.get("from", {}).get("username") or "").lower()
            owner = (db.setting(con, "tg_owner_username") or "").lower().lstrip("@")
            if not chat:
                if text == f"/start {db.setting(con, 'tg_pair_code')}" or (owner and uname == owner and text.startswith("/start")):
                    db.set_setting(con, "tg_chat_id", cid)
                    chat = cid
                    db.log(con, "assistant", "Ассистент подключён к Telegram владельца", "owner-assistant")
                    call(token, "sendMessage", {"chat_id": cid, "text": "✅ Я твой ассистент GTA Evolution. Буду присылать "
                         "готовые клипы с подписями и сводки каждые 3 часа.\n/status /money /pause /resume"})
                continue
            if cid != chat:
                continue                      # only the owner
            from clipper import boss
            key = next((k for k in boss.ANSWERS if text.lower().rstrip("?") == k.lower().rstrip("?")), None)
            if key or text.startswith("/start"):
                try:
                    ans = boss.ANSWERS[key](con) if key else "Я на связи. Каждое утро пришлю короткий отчёт. Остальное по кнопкам внизу."
                except Exception as e:
                    db.log(con, "error", f"Бот не смог ответить на «{text[:30]}»: {str(e)[:120]}", "owner-assistant")
                    ans = "Не смог собрать ответ. Ошибку записал, Claude её увидит."
                boss.send(con, ans)
            elif text.startswith("/money"):
                conf = json.loads((ROOT / "clipper" / "config.json").read_text(encoding="utf-8"))
                call(token, "sendMessage", {"chat_id": chat, "text": "\n\n".join(
                    f"💰 {c['name']}\n{c['payout']}\nТеги: {c['tags']}\n{c['url']}" for c in conf.get("campaigns", []))})
            elif text.startswith("/pause"):
                db.set_setting(con, "kill_switch", "on")
                call(token, "sendMessage", {"chat_id": chat, "text": "⏸ Клиппер на паузе"})
            elif text.startswith("/resume"):
                db.set_setting(con, "kill_switch", "off")
                call(token, "sendMessage", {"chat_id": chat, "text": "▶ Клиппер снова режет"})
            elif text.startswith("/here"):
                pass                                   # handled above for groups
            elif text.startswith("/forecast"):
                try:
                    from clipper.forecast import trend_report
                    call(token, "sendMessage", {"chat_id": chat, "text": trend_report(con)[:4000], "parse_mode": "HTML"})
                except Exception as e:
                    call(token, "sendMessage", {"chat_id": chat, "text": f"Прогноз не собрался: {str(e)[:100]}"})
            elif text.startswith("/help"):
                call(token, "sendMessage", {"chat_id": chat, "reply_markup": boss.KEYBOARD, "text": "Кнопки внизу: как дела, что выйдет, что нужно от тебя.\n\n"
                     "/pause остановит нарезку, /resume включит обратно.\nЛюбой другой текст сохраню для Claude."})
            elif text and not text.startswith("/"):
                # владелец пишет боту -> почта для Claude (следующая сессия читает data/owner_inbox.md первым делом)
                with open(ROOT / "data" / "owner_inbox.md", "a", encoding="utf-8") as fh:
                    fh.write(f"\n- [{time.strftime('%d.%m %H:%M')}] {text}\n")
                db.log(con, "assistant", f"Владелец написал боту (для Claude): {text[:120]}", "owner-assistant")
                call(token, "sendMessage", {"chat_id": chat, "reply_to_message_id": m.get("message_id"),
                     "text": "Записал. Claude увидит это, когда ты откроешь с ним чат: сам я выполнять просьбы не умею.",
                     "reply_markup": boss.KEYBOARD})
        if not chat:
            continue
        # the curator's picks (ВЫЛОЖИТЬ folders) -> video + full posting pack, clearly marked RU / EN and platform
        import re as _re
        for f in ([] if db.setting(con, "tg_hold") == "on" else sorted((ROOT / "ВЫЛОЖИТЬ").glob("*/*.mp4"))):
            if f.parent.name.startswith("✅"):
                continue
            m = _re.search(r"#(\d+)", f.stem)
            slot = folder_slot(f.parent.name)
            target = db.setting(con, slot)
            key = f"{m.group(1)}:{f.parent.name}" if m else f.name
            if key in sent or not target:          # no group bound yet -> wait, never send to the wrong place
                continue
            try:
                pack = compact_caption(f.with_suffix(".txt").read_text(encoding="utf-8"))
                head = f"👉 ВЫКЛАДЫВАТЬ В: {LABEL[slot]}\n\n"
                # the VIDEO itself must arrive (owner forwards it to people) — never a text card instead of it
                vid, res, err = tg_video(f), None, ""
                for attempt in range(2):
                    try:
                        with quiet_net():
                            res = call(token, "sendVideo", {"chat_id": target, "caption": (head + pack)[:1020],
                                                            "supports_streaming": "true"}, {"video": vid}, timeout=150)
                        break
                    except Exception as e:
                        err = str(e)[:120]
                        pick_route(token, force=True)      # route went bad -> re-measure and switch address
                        time.sleep(10)
                if res is None:
                    fails = json.loads(db.setting(con, "tg_fail") or "{}")
                    fails[key] = fails.get(key, 0) + 1
                    db.set_setting(con, "tg_fail", json.dumps(fails))
                    if fails[key] >= 2:                     # не блокируем бота вечно одним сбойным роликом
                        sent.add(key)
                        db.set_setting(con, "tg_sent", json.dumps(sorted(sent)))
                        db.log(con, "error", f"Telegram: видео {f.name} не ушло дважды ({err}) — пропускаю его", "owner-assistant")
                    else:
                        db.log(con, "error", f"Telegram: видео {f.name} не ушло ({err}) — повторю один раз", "owner-assistant")
                    break                                   # back to reading the owner's messages first
                if m and res.get("ok"):
                    msgmap = json.loads(db.setting(con, "tg_msgmap") or "{}")
                    msgmap[f"{target}:{res['result']['message_id']}"] = [int(m.group(1)), f.parent.name]
                    db.set_setting(con, "tg_msgmap", json.dumps(dict(list(msgmap.items())[-1500:])))
                sent.add(key)                               # one message = video + caption, nothing separate
                db.set_setting(con, "tg_sent", json.dumps(list(sent)[-3000:]))
            except Exception as e:
                print("send fail", f.name, e)
                break
        if False and time.time() - last_digest > 3 * 3600:      # replaced by the Excel report + morning brief
            last_digest = time.time()
            try:
                call(token, "sendMessage", {"chat_id": chat, "text": digest(con)})
            except Exception:
                pass


if __name__ == "__main__":
    main()
