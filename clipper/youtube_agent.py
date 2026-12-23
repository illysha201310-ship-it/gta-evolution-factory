"""YouTube agent: uploads clips from «ВЫЛОЖИТЬ/… YouTube Shorts» to the owner's channel as PRIVATE drafts with the
copywriter's title / description / tags — the owner only presses «Опубликовать» in YouTube Studio.
Also reads views of every Short on the channel, so the curator learns what actually works.

One-time setup (owner): see «ВЫЛОЖИТЬ/0 — СОЗДАТЬ ПРОФИЛИ (сначала это)/YouTube — дать доступ боту.txt»
    python -m clipper.youtube_agent login en      (opens Google in the browser, owner clicks «Разрешить»)
    python -m clipper.youtube_agent run           (loop: drafts + stats every 30 min)
"""
import socket as _sock
_orig_gai = _sock.getaddrinfo


def _ipv4_only(host, *a, **k):
    """IPv6 на ноутбуке ломается (таймауты до googleapis) — всегда IPv4, если он есть."""
    res = _orig_gai(host, *a, **k)
    v4 = [r for r in res if r[0] == _sock.AF_INET]
    return v4 or res


_sock.getaddrinfo = _ipv4_only

import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db  # noqa: E402

DATA = ROOT / "data"
SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly",
          "https://www.googleapis.com/auth/youtube"]          # update = schedule drafts
FOLDER = {"en": "🇺🇸 EN — YouTube Shorts", "ru": "🇷🇺 RU — YouTube Shorts",
          "en_unseen": "🇺🇸 EN — GTA 6 Unseen (секреты)", "ru_prikoly": "🇷🇺 RU — GTA 6 Приколы",
          "ru_dota_zxc": "🎮 DOTA — ZXC Moments", "ru_dota_stray": "🎮 DOTA — Дота Угар", "ru_dota_nix": "🎮 DOTA — Дота Хайлайты",
          "en_theories": "🇺🇸 EN — GTA 6 Theories (озвучка)", "en_cwc": "🇺🇸 EN — Chat Went Crazy"}
PER_RUN = 2          # drafts per run per channel (YouTube API quota: ~6 uploads/day on the free tier)


def creds(lang, interactive=False):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    tok = DATA / f"yt_token_{lang}.json"
    c = Credentials.from_authorized_user_file(str(tok)) if tok.exists() else None
    if c and c.expired and c.refresh_token:
        c.refresh(Request())
        tok.write_text(c.to_json(), encoding="utf-8")
    if (not c or not c.valid) and interactive:
        from google_auth_oauthlib.flow import InstalledAppFlow
        flow = InstalledAppFlow.from_client_secrets_file(str(DATA / "yt_client_secret.json"), SCOPES)
        c = flow.run_local_server(port=0, prompt="consent")
        tok.write_text(c.to_json(), encoding="utf-8")
    return c if c and c.valid else None


def api(lang):
    from googleapiclient.discovery import build
    c = creds(lang)
    return build("youtube", "v3", credentials=c, cache_discovery=False) if c else None


def parse_pack(txt):
    title = re.search(r"НАЗВАНИЕ \(Title\):\n(.+)", txt)
    desc = re.search(r"ОПИСАНИЕ \(Description\):\n(.+?)\n\nТЕГИ", txt, re.S)
    tags = re.search(r"ТЕГИ \(поле «Теги» в YouTube\):\n(.+)", txt)
    return (title.group(1).strip()[:100] if title else None,
            desc.group(1).strip()[:4900] if desc else "",
            [t.strip() for t in tags.group(1).split(",")][:15] if tags else [])


def channel_map(con):
    """Which connected channel (token slot) gets which posting queue — set explicitly by the owner.
    setting yt_channels = {"en2": "en", "en": null}; a slot with no queue only reads stats, never uploads."""
    return json.loads(db.setting(con, "yt_channels") or "{}")


def slots():
    return sorted(p.stem.replace("yt_token_", "") for p in DATA.glob("yt_token_*.json"))



SLOTS_DE = [(1, 30), (4, 0)]                # US вечер: 2 Shorts в день максимум (решение владельца)
SLOTS_RU = [(17, 0), (20, 0)]               # RU вечер (19:00 и 22:00 МСК): 2 Shorts в день максимум
MIN_CLEAR = 4                               # ниже: случайному зрителю непонятно, что происходит
GTA_SLOTS = ("us2", "us3", "ru2")           # сюда только ролики, где GTA видно в кадре
MAX_AHEAD = 4                               # запас на 2 дня: ноут бывает без интернета (раздача с телефона) — отложка не должна пустеть


def de_time(ts):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return datetime.fromtimestamp(ts, ZoneInfo("Europe/Berlin")).strftime("%d.%m %H:%M")


def scheduled(con, slot):
    return [t for t in json.loads(db.setting(con, f"yt_sched_{slot}") or "[]") if t > time.time()]


def next_slot(con, slot):
    """Earliest free publishing slot (Germany time on this laptop) that is at least 40 min away."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    taken = set(int(t) for t in scheduled(con, slot))
    day = datetime.now(ZoneInfo("Europe/Berlin")).replace(second=0, microsecond=0)   # owner lives in Germany
    for d in range(0, 10):
        for h, m in ([(2, 30)] if slot == "en2" else SLOTS_RU if (channel_map(con).get(slot) or "").startswith("ru") else SLOTS_DE):
            cand = (day + timedelta(days=d)).replace(hour=h, minute=m)
            ts = int(cand.timestamp())
            if ts > time.time() + 2400 and ts not in taken:
                return ts
    return int(time.time() + 86400)


def book(con, slot, ts):
    s = scheduled(con, slot) + [ts]
    db.set_setting(con, f"yt_sched_{slot}", json.dumps(sorted(s)))


def rfc(ts):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def lang_ok(lang, title):
    """Hard guard: RU channel gets only Russian titles, US channel only non-Russian ones."""
    ru = bool(re.search(r"[а-яё]", title.lower()))
    return ru if lang == "ru" else not ru


def schedule_waiting(con, slot):
    """Our drafts that are still private and not scheduled -> give them a publishing slot (owner: publish by itself)."""
    if channel_map(con).get(slot) not in FOLDER:
        return 0
    yt = api(slot)
    if not yt:
        return 0
    ours = json.loads(db.setting(con, f"yt_uploaded_{slot}") or "{}")
    done = json.loads(db.setting(con, f"yt_sched_map_{slot}") or "{}")
    bad = {str(r[0]) for r in con.execute("SELECT id FROM clips WHERE status='rejected'")}
    ids = [v for c, v in ours.items() if v not in done and c not in bad]      # забракованный клип в расписание не возвращаем
    n = 0
    for k in range(0, len(ids), 50):
        for v in yt.videos().list(part="status,snippet", id=",".join(ids[k:k + 50])).execute().get("items", []):
            st = v["status"]
            if st.get("privacyStatus") != "private" or st.get("publishAt"):
                done[v["id"]] = st.get("publishAt") or "public"
                continue
            if not lang_ok((channel_map(con).get(slot) or "en")[:2], v["snippet"]["title"]):
                done[v["id"]] = "locked-wrong-language"
                db.log(con, "warn", f"YouTube-агент: «{v['snippet']['title'][:50]}» — не тот язык для этого канала, "
                                    "не публикую", "youtube-agent")
                continue
            if len(scheduled(con, slot)) >= MAX_AHEAD:
                break
            ts = next_slot(con, slot)
            yt.videos().update(part="status", body={"id": v["id"], "status": {
                "privacyStatus": "private", "publishAt": rfc(ts), "selfDeclaredMadeForKids": False}}).execute()
            book(con, slot, ts)
            done[v["id"]] = rfc(ts)
            n += 1
            db.log(con, "published", f"YouTube-агент: «{v['snippet']['title'][:60]}» запланирован на "
                                     f"{de_time(ts)} (Германия)", "youtube-agent")
    db.set_setting(con, f"yt_sched_map_{slot}", json.dumps(done))
    return n


def upload_drafts(con, slot):
    """Загрузка под замком: два процесса не могут грузить на один канал одновременно (были дубли 22.11)."""
    import os
    lock = DATA / f"yt_lock_{slot}"
    try:
        if lock.exists() and time.time() - lock.stat().st_mtime > 1800:
            lock.unlink()                          # завис старый замок
        fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.close(fd)
    except FileExistsError:
        return 0
    try:
        return _upload_drafts(con, slot)
    finally:
        lock.unlink(missing_ok=True)


def _upload_drafts(con, slot):
    lang = channel_map(con).get(slot)
    if lang not in FOLDER:
        return 0                              # no queue assigned to this channel: never upload
    yt = api(slot)
    if not yt:
        return 0
    from googleapiclient.http import MediaFileUpload
    done = json.loads(db.setting(con, f"yt_uploaded_{slot}") or "{}")
    n = 0
    for f in sorted((ROOT / "ВЫЛОЖИТЬ" / FOLDER[lang]).glob("*.mp4")):
        m = re.search(r"#(\d+)$", f.stem)
        if not m or m.group(1) in done or n >= PER_RUN:
            continue
        hot_at = None
        if len(scheduled(con, slot)) >= MAX_AHEAD:
            # ПРИОРИТЕТ: горячий ролик (Moment Map / тема, которая взрывается) встаёт ПЕРЕД уже запланированными
            row = con.execute("SELECT * FROM clips WHERE id=?", (int(m.group(1)),)).fetchone()
            hot = False
            if row:
                r = dict(row)
                try:
                    from clipper.attention_hunter import hot_boost
                    hot = (r.get("source_id") or "").startswith("mmap:") or hot_boost(con, r) >= 3
                except Exception:
                    hot = (r.get("source_id") or "").startswith("mmap:")
            fut = sorted(t for t in scheduled(con, slot) if t > time.time() + 40 * 60)
            break                                     # анти-спам: никаких загрузок сверх лимита, даже для горячих тем
            hot_at = fut[0] - 20 * 60                 # за 20 мин до самого раннего запланированного
        title, desc, tags = parse_pack(f.with_suffix(".txt").read_text(encoding="utf-8"))
        if not title or not lang_ok(lang[:2], title):
            continue
        key = f"qc_final_{m.group(1)}"             # последняя проверка глазами: букмекеры, нагота, секс-сцены
        row = dict(con.execute("SELECT * FROM clips WHERE id=?", (int(m.group(1)),)).fetchone() or {})
        is_mix, gate = (row.get("source_id") or "").startswith("mix:"), {}
        if db.setting(con, key) != ("ok" if is_mix else "ok2"):
            try:
                from clipper.mix import final_ok
                final_ok.last = {}
                good, why = final_ok(f, m.group(1), None if is_mix else {**row, "title": title, "lang": lang[:2]})
                gate = final_ok.last
            except Exception as e:
                good, why = False, f"проверка не ответила ({str(e)[:60]})"
            if not good:
                if "проверка не ответила" == why:      # лимит Claude: остальные тоже не пройдут, пробуем всю очередь через 10 минут
                    db.log(con, "warn", "YouTube-агент: проверка роликов молчит (похоже, кончился лимит Claude), повторю через 10 минут", "youtube-agent")
                    raise RuntimeError("limit: No such file")
                if "не ответила" not in why and "не читаются" not in why:
                    db.update(con, "clips", int(m.group(1)), status="rejected")
                db.log(con, "qc", f"YouTube-агент: #{m.group(1)} не выложен: {why}", "youtube-agent")
                continue
            if not is_mix and good:
                clear = gate.get("clear")
                if isinstance(clear, (int, float)) and clear < MIN_CLEAR:
                    db.update(con, "clips", int(m.group(1)), status="rejected", error=f"скучно или непонятно: {clear}/10")
                    db.log(con, "qc", f"YouTube-агент: #{m.group(1)} не выложен: зритель не поймёт ({clear}/10)", "youtube-agent")
                    continue
                if slot in GTA_SLOTS and gate.get("gta") is False:      # в кадре не GTA: отдаём каналу «любая тема»
                    db.update(con, "clips", int(m.group(1)), category="Just Chatting", stream_title="")
                    db.log(con, "qc", f"YouTube-агент: #{m.group(1)} снят с GTA-канала: в кадре нет GTA", "youtube-agent")
                    continue
                new = re.sub(r"\s*#\w+", "", str(gate.get("title") or "")).strip()
                if 12 <= len(new) <= 80 and lang_ok(lang[:2], new) and (gate.get("gta") or not re.search(r"GTA|ГТА", new, re.I)):
                    title = new + " #shorts"
                    db.update(con, "clips", int(m.group(1)), title=new)
            db.set_setting(con, key, "ok" if is_mix else "ok2")
        ad = bool((json.loads((ROOT / "clipper" / "config.json").read_text(encoding="utf-8")).get("ads") or {}).get(lang[:2])) \
            and "Playerok" in f.with_suffix(".txt").read_text(encoding="utf-8")      # реклама выключена → метки нет
        try:
            from clipper.promo import add as _promo
            desc = _promo(con, slot, desc, lang)
        except Exception:
            pass
        body = {"snippet": {"title": title, "description": desc, "tags": tags, "categoryId": "20",
                            "defaultLanguage": lang[:2], "defaultAudioLanguage": lang[:2]},
                "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False,
                           "containsSyntheticMedia": False, "publishAt": rfc(hot_at or next_slot(con, slot))}}
        if ad:
            body["paidProductPlacementDetails"] = {"hasPaidProductPlacement": True}
        req = yt.videos().insert(part="snippet,status" + (",paidProductPlacementDetails" if ad else ""), body=body,
                                 media_body=MediaFileUpload(str(f), chunksize=4 * 1024 * 1024, resumable=True))
        resp = None
        while resp is None:
            _, resp = req.next_chunk()
        done[m.group(1)] = resp["id"]
        try:                                       # фирменная обложка (виден в поиске/на канале)
            cov = f.with_suffix(".jpg")
            if cov.exists():
                yt.thumbnails().set(videoId=resp["id"], media_body=MediaFileUpload(str(cov), mimetype="image/jpeg")).execute()
        except Exception as e:
            db.log(con, "warn", f"YouTube-агент: обложка не поставилась ({str(e)[:80]})", "youtube-agent")
        db.set_setting(con, f"yt_uploaded_{slot}", json.dumps(done))
        # the clip stays «approved»: it may still wait in the TikTok queue; the curator drops it from this YouTube queue
        pa = resp.get("status", {}).get("publishAt")
        if pa:
            from datetime import datetime
            ts = int(datetime.fromisoformat(pa.replace("Z", "+00:00")).timestamp())
            book(con, slot, ts)
            sm = json.loads(db.setting(con, f"yt_sched_map_{slot}") or "{}")
            sm[resp["id"]] = pa
            db.set_setting(con, f"yt_sched_map_{slot}", json.dumps(sm))
        db.log(con, "published", f"YouTube-агент: #{m.group(1)} загружен и запланирован"
                                 f"{' на ' + de_time(ts) + ' по Германии' if pa else ''} (сам выйдет)",
               "youtube-agent")
        n += 1
    return n


def stats(con, lang):
    """Views of the latest Shorts -> settings yt_stats_{lang} (the curator/learning reads it)."""
    yt = api(lang)
    if not yt:
        return
    ch = yt.channels().list(part="contentDetails", mine=True).execute()["items"][0]
    up = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    ids = [i["contentDetails"]["videoId"] for i in
           yt.playlistItems().list(part="contentDetails", playlistId=up, maxResults=50).execute()["items"]]
    if not ids:
        return
    vids = yt.videos().list(part="snippet,statistics,status", id=",".join(ids)).execute()["items"]
    out = [{"id": v["id"], "title": v["snippet"]["title"], "views": int(v["statistics"].get("viewCount", 0)),
            "likes": int(v["statistics"].get("likeCount", 0)), "status": v["status"]["privacyStatus"],
            "at": v["snippet"]["publishedAt"]} for v in vids]
    db.set_setting(con, f"yt_stats_{lang}", json.dumps(out, ensure_ascii=False))


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "login":
        tok = DATA / f"yt_token_{sys.argv[2]}.json"
        bak = tok.with_suffix(".bak")
        if tok.exists():
            tok.replace(bak)                       # force a fresh consent (e.g. new permission scopes)
        ok = creds(sys.argv[2], interactive=True)
        if not ok and bak.exists():
            bak.replace(tok)
        print("OK" if ok else "не удалось")
        return
    while True:
        con, offline, limit = db.init(), False, False
        for slot in slots():
            try:
                schedule_waiting(con, slot)
                if time.time() > float(db.setting(con, f"yt_upload_block_{slot}") or 0):
                    upload_drafts(con, slot)
                stats(con, slot)
            except Exception as e:
                msg = str(e)
                if re.search(r"No such file|EOF occurred|Max retries|getaddrinfo|timed out|Connection (aborted|reset)|Unable to find the server", msg):
                    limit = msg.startswith("limit")
                    offline = True                       # ноутбук только включили, сети ещё нет: повтор через минуту, а не через полчаса
                    break
                if "exceeded the number of videos" in msg or "uploadLimitExceeded" in msg:
                    # YouTube daily upload cap for this channel: wait a day instead of hammering it
                    db.set_setting(con, f"yt_upload_block_{slot}", str(time.time() + 24 * 3600))
                    db.log(con, "error", f"YouTube-агент ({slot}): дневной лимит загрузок YouTube исчерпан — пауза 24 ч. "
                                         f"Поднять лимит: подтвердить канал на youtube.com/verify", "youtube-agent")
                else:
                    db.log(con, "error", f"YouTube-агент ({slot}): {msg[:160]}", "youtube-agent")
        con.close()
        time.sleep(600 if limit else 60 if offline else 1800)


if __name__ == "__main__":
    main()
