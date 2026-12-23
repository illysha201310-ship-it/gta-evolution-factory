"""«Главред TikTok» — head of content. Ranks every approved clip by what makes short videos go viral and keeps
ready-to-post folders filled with only the best ones, strictly separated by language and platform:

    ВЫЛОЖИТЬ/
      🇷🇺 RU — TikTok/            01 — Злой — грязюка.mp4  +  .txt (готовая подпись)
      🇷🇺 RU — YouTube Shorts/
      🇺🇸 EN — TikTok/
      🇺🇸 EN — YouTube Shorts/
      ✅ ВЫЛОЖЕНО — перетащи сюда/    (moved files are marked as published)

Viral signals used (all from real data): how hard chat exploded and how many people reacted, community-clip
views, laughter/shock in chat, length sweet spot 12–30 s (retention), the streamer talking, paid campaign bonus.
"""
import json
import math
import os
import re
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db  # noqa: E402
from clipper import publish  # noqa: E402

BASE = ROOT / "ВЫЛОЖИТЬ"
FOLDERS = {("en", "shorts"): "🇺🇸 EN — YouTube Shorts", ("en", "unseen"): "🇺🇸 EN — GTA 6 Unseen (секреты)",
           ("en", "cwc"): "🇺🇸 EN — Chat Went Crazy",
           ("ru", "prikoly"): "🇷🇺 RU — GTA 6 Приколы", ("ru", "shorts"): "🇷🇺 RU — YouTube Shorts",   # живой канал первым
           ("ru", "dota_zxc"): "🎮 DOTA — ZXC Moments", ("ru", "dota_stray"): "🎮 DOTA — Дота Угар",
           ("ru", "dota_nix"): "🎮 DOTA — Дота Хайлайты",
           ("en", "tiktok"): "🇺🇸 EN — TikTok", ("ru", "tiktok"): "🇷🇺 RU — TikTok"}   # каналы YouTube первыми
# Dota-канал «Дота Угар»: лучшие Dota-моменты ВСЕХ топ-стримеров СНГ (у одного ZXCURSED клипов в 4 раза меньше, чем у Nix)
DOTA_ALL = ("lizok_ssk", "nix", "stray228", "zxcursed", "by_owl", "rostikfacekid", "lenagol0vach", "lizzka")
CWC = ("xqc", "zackrawrr", "caseoh_", "jynxzi")       # Chat Went Crazy: свои стримеры (хиты канала — xQc и Asmongold)
OLD_BANNER = 1764543600 + 365 * 86400                 # 01.12.2026 00:00 DE: до этого в RU GTA-клипы вшит неактуальный Playerok
DOTA_Q = {"dota_zxc": DOTA_ALL, "dota_stray": ("stray228",), "dota_nix": ("nix",)}   # у каждого Dota-канала свой стример
# ниши отдельных каналов: у каждого канала СВОЯ очередь, без дублей между каналами
NICHE_Q = {"unseen": {"secret", "easter", "glitch", "graphics", "cars", "vicecity", "radio", "first", "girl"},
           "prikoly": {"npc", "crash", "police", "laugh", "glitch", "scream", "money", "easter", "any"}}
BEST_TIME = {"ru": "18:00–22:00 по Москве (16:00–20:00 по Германии)",
             "en": "7–10 PM US Eastern (01:00–04:00 по Германии) или 12–2 PM ET (18:00–20:00 по Германии)"}
DONE = "✅ ВЫЛОЖЕНО — перетащи сюда"
LAUGH = re.compile(r"KEKW|LUL|OMEGALUL|ICANT|xdd|аха|хах|ору|LMAO|LOL|😂|🤣|💀", re.I)
SHOCK = re.compile(r"WTF|жест|пздц|😱|😳|NAH|OMG|INSANE|CRAZY", re.I)


_CON = None
_BOOST = {}          # creative director's sub-niche priorities (setting niche_boost), refreshed every curator pass


_PERF = {"t": 0, "m": {}}


def streamer_boost(login):
    """Рейтинг стримера по средним просмотрам наших опубликованных роликов (только живые каналы).
    ≈ +4…+8 для тех, кто набирает тысячи; минус для тех, кто стабильно в нулях; новичков не трогаем."""
    import math
    if time.time() - _PERF["t"] > 3600 and _CON is not None:
        agg = {}
        for slot in ("ru2", "us3", "dota1", "us2", "en"):   # en/us2 — с меньшим весом (каналы были придушены)
            w = 0.5 if slot in ("en", "us2") else 1.0
            up = json.loads(db.setting(_CON, f"yt_uploaded_{slot}") or "{}")
            stats = {v["id"]: v for v in json.loads(db.setting(_CON, f"yt_stats_{slot}") or "[]")}
            for cid, vid in up.items():
                v = stats.get(vid) if isinstance(vid, str) else None
                if not v or v.get("status") != "public":
                    continue
                r = _CON.execute("SELECT channel FROM clips WHERE id=?", (int(cid),)).fetchone()
                if r:
                    a = agg.setdefault(r[0], [0.0, 0.0])
                    a[0] += w * v.get("views", 0)
                    a[1] += w
        m = {}
        for login_, (tot, n) in agg.items():
            avg = tot / max(n, 0.01)
            b = max(-5.0, min(8.0, (math.log10(avg + 1) - 2) * 4))
            m[login_] = b if n >= 2 else b / 2            # мало данных — половинный вес
        _PERF.update(t=time.time(), m=m)
        try:
            db.set_setting(_CON, "streamer_perf", json.dumps({k: round(v, 2) for k, v in sorted(m.items(), key=lambda x: -x[1])}))
        except Exception:
            pass
    return _PERF["m"].get(login, 0.0)


_HOT = [0.0, set()]


def hot_names(con):
    if time.time() - _HOT[0] > 1800:
        try:
            r = json.loads(db.setting(con, "radar_rules") or "{}")
            _HOT[1] = {str(n).lower() for g in r.values() for n in (g.get("hot_streamers") or [])}
        except Exception:
            _HOT[1] = set()
        _HOT[0] = time.time()
    return _HOT[1]


def viral_score(c, conf):
    s = 0.0
    try:
        from clipper.originality import niche
        s += _BOOST.get(niche(c), 0.0)
    except Exception:
        pass
    # АВАНГАРД: свежий момент с идущего стрима важнее старого — кто выложил первым, тот и забрал просмотры
    try:
        bt = float(c.get("burst_ts") or 0)
        if bt > 1e9:                                   # live capture (VOD clips carry an in-stream offset)
            age_h = (time.time() - bt) / 3600
            s += 6.0 if age_h < 3 else 4.0 if age_h < 8 else 2.0 if age_h < 24 else 0.0
    except Exception:
        pass
    try:                                               # Охотник за вниманием: клип про то, что сейчас взрывается
        from clipper.attention_hunter import hot_boost
        s += hot_boost(_CON, c) if _CON is not None else 0.0
    except Exception:
        pass
    # QC «ожидание без развязки»: отсчёт / «wait» / загрузка, а реакции нет — в Shorts не работает (урок: Lacy-отсчёт)
    tr = (c.get("transcript") or "").lower()
    if re.search(r"(10|ten)[, ]+(9|nine)[, ]+(8|eight)|seconds?.*seconds?|countdown|loading|wait wait wait|отсч[её]т|секунд", tr)             and (c.get("emotion") or 0) < 5:
        s -= 6.0
    if (c.get("channel") or "") == "buster":
        s += 5.0                                       # Бустер — самый смотрибельный и платный (Playerok) в РУ
    if _CON is not None and len(c.get("streamer") or "") > 2 and any(c["streamer"].lower() in h for h in hot_names(_CON)):
        s += 2.0                                       # радар: этот стример сейчас набирает и у других нарезчиков
    s += streamer_boost(c.get("channel") or "")       # кто реально стреляет на НАШИХ каналах (пересчёт раз в час)
    if (c.get("source_id") or "").startswith("tw:"):
        s += min(5.0, max(0.0, math.log10(max(c["n_users"] or 1, 1)) - 2) * 1.6)     # proven by viewers
    else:
        s += min(4.0, (c["score"] or 0) / 1.5) + min(2.0, math.log10(max(c["n_users"] or 1, 1)))
    top = " ".join(json.loads(c["top_msgs"] or "[]")) if isinstance(c["top_msgs"], str) else ""
    s += 2.0 if LAUGH.search(top) else 1.2 if SHOCK.search(top) else 0
    d = c["duration"] or 0
    s += 2.0 if 12 <= d <= 30 else 1.0 if d <= 45 else 0
    s += 1.0 if len((c["transcript"] or "").split()) >= 10 else 0
    s += min(4.0, (c.get("emotion") or 0) * 0.6)                                      # streamer actually lost it
    # понятно без контекста (так режут платные клип-сети): деньги, отношения, «ухожу», конфликт, другие стримеры
    if re.search(r"\$\s?\d|\d+\s?(k|тыс|тысяч|миллион|million|lyam|ляма?)\b|деньг|money|девушк|girlfriend|жена|wife|"
                 r"бросил|i quit|ухожу|бан|banned|подрал|fight|ex\b|бывш|бустер|buster|kai|xqc|speed", tr):
        s += 2.5
    if publish.campaign_for(conf, c["channel"], c.get("source_id")):
        s += 8.0                                                                        # pays: always first
    elif music_campaign(c, conf):
        s += 3.0                                                                        # it pays per view
    return round(s, 2)



def music_campaign(c, conf):
    """EN clip of a streamer without own campaign, rendered after the music track was added -> it carries the track."""
    if (c["lang"] or "ru") != "en" or publish.campaign_for(conf, c["channel"], c.get("source_id")):
        return None
    mus = ((conf.get("ads") or {}).get("en") or {}).get("music")
    f = ROOT / mus if mus else None
    if not (f and f.exists() and (c["created_at"] or 0) > f.stat().st_mtime):
        return None
    return next((k for k in conf.get("campaigns", []) if k.get("type") == "music" and k.get("active")), None)

def caption(c, platform, conf):
    camp = publish.campaign_for(conf, c["channel"], c.get("source_id")) or music_campaign(c, conf)
    tags = camp["tags"] + " " if camp else ""
    t, tag = c["title"], c["channel"]
    htag = re.sub(r"\W", "", c["streamer"]).lower() or tag
    if c["lang"] == "en":
        if platform == "tiktok":
            return f"{t} 😭 {tags}#{htag} #twitch #gta6 #fyp #streamer\n\nstream: twitch.tv/{tag}"
        return f"НАЗВАНИЕ (Title):\n{t} #shorts\n\nОПИСАНИЕ (Description):\nCredit: {c['streamer']} (Twitch: {tag})\n" \
               f"{tags}#shorts #{htag} #gta6 #twitch"
    ad = "\n\n⚠ В ролике реклама Playerok: при загрузке включи «Раскрытие контента / Реклама»." if not camp else ""
    promo = ((conf.get("ads") or {}).get("ru") or {}).get("promo_text", "") if not camp else ""
    promo = f"\n\n{promo}" if promo else ""
    if platform == "tiktok":
        return f"{t} 😂 #{htag} #твич #gta6 #стример #нарезки #fyp\n\nстрим: twitch.tv/{tag}{promo}{ad}"
    return f"НАЗВАНИЕ:\n{t} #shorts\n\nОПИСАНИЕ:\nМомент со стрима {c['streamer']} (Twitch: {tag})\n" \
           f"#shorts #{htag} #twitch #gta6 #нарезки{ad.replace('Раскрытие контента / Реклама', 'Платная реклама')}"



def hype_pack(c, platform, conf, rank):
    """Everything needed to post for reach: caption, first comment, time, cover, rules."""
    en = (c["lang"] or "ru") == "en"
    camp = publish.campaign_for(conf, c["channel"], c.get("source_id")) or music_campaign(c, conf)
    first = {True: ["what would you do here?? 😭", "chat was NOT ready for this 💀", "rate this 1-10 👇"],
             False: ["что бы ты сделал на его месте? 😭", "чат был не готов 💀", "оцени момент от 1 до 10 👇"]}[en]
    try:
        from clipper import copywriter
        _con = db.connect()
        d = copywriter.get(_con, c, platform)
        _con.close()
        promo = ((conf.get("ads") or {}).get("ru") or {}).get("promo_text", "") if not (camp or en) else ""
        dota = "Dota" in (c.get("category") or "")      # Dota: рекламы нет → и пометки «Платная реклама» нет
        ad = "" if (camp or en or dota) else ("\n\n⚠ В ролике реклама Playerok: включи «Раскрытие контента → Реклама бренда»."
                                     if platform == "tiktok" else "\n\n⚠ В ролике реклама Playerok: включи «Платная реклама».")
        cap = copywriter.caption_block(c, platform, conf, d, camp, f"\n\n{promo}" if promo else "", ad)
        first_c = d.get("comment") or first[rank % 3]
    except Exception:
        cap, first_c = caption(c, platform, conf), first[rank % 3]
    lines = [f"#{rank} в очереди · рейтинг Главреда {c['vs']} · {'🇺🇸 АНГЛИЙСКИЙ канал' if en else '🇷🇺 РУССКИЙ канал'} · "
             f"{'TikTok' if platform == 'tiktok' else 'YouTube Shorts'}", "",
             "━━ ПОДПИСЬ / ОПИСАНИЕ (скопируй) ━━", cap, "",
             "━━ ПЕРВЫЙ КОММЕНТАРИЙ (напиши сам и закрепи) ━━", first_c, "",
             f"━━ КОГДА ВЫКЛАДЫВАТЬ ━━\n{BEST_TIME['en' if en else 'ru']}. Не больше 1 ролика в 2–3 часа на аккаунт.", "",
             "━━ ДЛЯ ВЗЛЁТА ━━",
             "• Ролик уже зациклен: конец перетекает в начало — не обрезай его.",
             "• Обложку не меняй: первый кадр — хук.",
             "• Первые 30 минут отвечай на комментарии — алгоритм это видит.",
             "• Не удаляй ролик, даже если мало просмотров: TikTok/Shorts часто «догоняют» через 1–3 дня."]
    if platform == "tiktok":
        lines.append("• TikTok: можно добавить трендовый звук на громкости 1–3% (оригинальный звук оставь на 100%).")
    else:
        lines.append("• Shorts: в названии оставь #shorts, длина до 60 сек уже соблюдена.")
    if camp:
        lines += ["", f"━━ 💰 ДЕНЬГИ: КАМПАНИЯ {camp['name']} ━━", f"{camp['payout']}. Обязательно: {camp['tags']} в подписи, "
                  f"стример в кадре (есть).", f"После публикации вставь ссылку на пост сюда: {camp['url']}",
                  "💡 Этот же ролик кампания оплачивает и в Instagram Reels, и в X — выложи туда тоже и сдай каждую ссылку отдельно."]
    elif not en and "Dota" not in (c.get("category") or ""):
        lines += ["", "━━ ⚠ РЕКЛАМА ━━", "В ролике реклама Playerok: включи «Раскрытие контента → Реклама бренда»."]
    return "\n".join(lines) + "\n"

def safe(s, n=50):
    s = re.sub(r'[<>:"/\\|?*«»“”\n\r\t]', "", s).strip()
    return s[:n].rstrip(" .")


def refresh(con, conf):
    global _BOOST, _CON
    _CON = con
    _BOOST = json.loads(db.setting(con, "niche_boost") or "{}")
    cq = conf.get("curator", {})
    quota = {"tiktok": cq.get("tiktok_per_lang", 5), "shorts": cq.get("shorts_per_lang", 5), "unseen": 3, "cwc": 3, "prikoly": 3, "dota_zxc": 3, "dota_stray": 3, "dota_nix": 3}
    BASE.mkdir(exist_ok=True)
    done_dir = BASE / DONE
    done_dir.mkdir(exist_ok=True)
    # 1) files the owner moved to «ВЫЛОЖЕНО» -> published
    for f in done_dir.glob("*.mp4"):
        m = re.search(r"#(\d+)", f.stem)
        if m:
            cid = int(m.group(1))
            row = con.execute("SELECT status FROM clips WHERE id=?", (cid,)).fetchone()
            if row is not None and row[0] != "published":      # sqlite Row never equals a tuple -> was re-logged forever
                db.update(con, "clips", cid, status="published", decided_at=db.now())
                db.log(con, "published", f"Клип #{cid} выложен владельцем ({f.parent.name})", "tiktok-head")
    # 2) rank candidates
    rows = [dict(r) for r in con.execute("SELECT * FROM clips WHERE status='approved' AND file_path IS NOT NULL "
                                         "AND created_at > ?", (time.time() - max(cq.get("max_age_h", 48), 336) * 3600,))]   # весь запас 2 недели; свежесть даёт бонус
    for c in rows:
        c["vs"] = viral_score(c, conf)
    from clipper import copywriter
    pins_all = json.loads(db.setting(con, "curator_pins") or "{}")
    for k, ids in copywriter.manual_places().items():
        pins_all[k] = list(dict.fromkeys(pins_all.get(k, []) + ids))
    pinned_anywhere = {i for ids in pins_all.values() for i in ids}
    used = set()
    uploaded_any = set()
    for (v,) in con.execute("SELECT value FROM settings WHERE key LIKE 'yt_uploaded_%'").fetchall():
        uploaded_any |= {int(i) for i in json.loads(v or "{}")}
    chosen_all = []
    picked_total = 0
    for (lang, platform), name in FOLDERS.items():
        d = BASE / name
        d.mkdir(exist_ok=True)
        if quota.get(platform, 1) <= 0:                # очередь выключена (TikTok вручную не выкладывается): папку чистим
            for f in d.iterdir():
                f.unlink(missing_ok=True)
            continue
        mine = set(pins_all.get(f"{lang}_{platform}", []))
        if platform != "tiktok":                      # already uploaded to the YouTube channel of this queue -> done here
            qkey = lang if platform == "shorts" else f"{lang}_{platform}"
            ymap = json.loads(db.setting(con, "yt_channels") or "{}")
            for yslot, ylang in ymap.items():
                if ylang == qkey:
                    up = {int(i) for i in json.loads(db.setting(con, f"yt_uploaded_{yslot}") or "{}")}
                    used.update(up)
                    mine -= up                    # only what is already on THIS YouTube channel, not TikTok picks
            if qkey not in ymap.values():
                continue                          # очередь без канала (пауза) не забирает клипы у работающих каналов
        pool = sorted((c for c in rows if (c["lang"] or "ru") == lang and (c["id"] not in used or c["id"] in mine)
                       and (c["id"] not in pinned_anywhere or c["id"] in mine)), key=lambda c: -c["vs"])
        if platform != "tiktok":                       # клип, вышедший на ЛЮБОМ нашем канале, второй раз не идёт
            pool = [c for c in pool if c["id"] not in uploaded_any or c["id"] in mine]
        pool = [c for c in pool if c["channel"] != "tumblurr"                        # итальянский стример
                and not (c["lang"] == "ru" and "Dota" not in (c.get("category") or "") and (c["created_at"] or 0) < OLD_BANNER)]
        if platform == "cwc":                          # Chat Went Crazy: лучшие моменты EN-стримеров из ЛЮБОЙ категории (IRL, Just Chatting, игры)
            pool = [c for c in pool if "Dota" not in (c.get("category") or "")]
        elif lang == "en" and platform in ("shorts", "unseen"):
            pool = [c for c in pool if c["channel"] not in CWC]
        is_gta = lambda c: bool(re.search(r"Grand Theft|GTA", f"{c.get('category') or ''} {c.get('stream_title') or ''}")) or (c.get("source_id") or "").startswith(("mmap:", "compile:", "mix:"))
        if platform in DOTA_Q:
            pool = [c for c in pool if c["channel"] in DOTA_Q[platform] and "Dota" in (c.get("category") or "")]
        elif platform == "cwc" or (lang == "ru" and platform == "shorts"):
            pool = [c for c in pool if "Dota" not in (c.get("category") or "")]   # общие каналы стримеров: не только GTA
        else:
            pool = [c for c in pool if is_gta(c)]          # GTA-каналы: только GTA
        if platform in NICHE_Q:
            from clipper.originality import niche as _niche
            own = [c for c in pool if _niche(c) in NICHE_Q[platform] and (platform != "prikoly" or c["channel"] != "buster")]
            pool = own if len(own) >= 2 or platform != "unseen" else pool      # своих тем нет: лучше хороший GTA-клип, чем пустой канал
        # LEARNING: the quality bar rises 1% every time there are enough clips above it (we have a surplus),
        # and eases 1% only when supply runs short, so each batch is at least as good as the last one.
        bkey = f"learn_bar_{lang}_{platform}"
        bar = float(db.setting(con, bkey) or 0) or (pool[min(len(pool), quota[platform]) - 1]["vs"] * 0.9 if pool else 0)
        above = [c for c in pool if c["vs"] >= bar]
        if len(above) >= quota[platform]:
            best, new_bar = above[:quota[platform]], bar * 1.01
        else:
            best, new_bar = (above + [c for c in pool if c["vs"] < bar])[:quota[platform]], bar * 0.99
        db.set_setting(con, bkey, f"{new_bar:.3f}")
        # owner's urgent picks go first (setting curator_pins = {"en_tiktok": [ids]}), until they are posted
        pins = [i for i in pins_all.get(f"{lang}_{platform}", []) if i in mine]   # uploaded ones dropped above
        pinned = [dict(r) for i in pins for r in con.execute(
            "SELECT * FROM clips WHERE id=? AND status='approved' AND file_path IS NOT NULL", (i,))]
        for c in pinned:
            c["vs"] = viral_score(c, conf)
        # Агент оригинальности: no two clips of one moment, max 2 per streamer, no same streamer twice in a row
        from clipper import originality
        cand = above + [c for c in pool if c["vs"] < bar]
        cand = [c for c in cand if (ROOT / c["file_path"]).exists()]
        pinned = [c for c in pinned if (ROOT / c["file_path"]).exists()]   # уборщик мог удалить файл
        best = originality.pick(cand, quota[platform], pinned, taken=[c for c in chosen_all if c["id"] not in mine])
        chosen_all.extend(best)
        used.update(c["id"] for c in best)            # a clip goes to one platform only (no duplicate uploads)
        want = {}
        for i, c in enumerate(best, 1):
            c['_rank'] = i
            try:
                ttl = copywriter.get(con, c, platform)["title"]
            except Exception:
                ttl = c['title'].split(':', 1)[-1]
            stem = f"{i:02d} — {c['streamer']} — {safe(ttl.replace('#shorts', ''))} #{c['id']}"
            want[stem] = c
        for f in d.iterdir():                          # drop what is no longer in the top
            if f.stem not in want:
                f.unlink(missing_ok=True)
        for stem, c in want.items():
            i = c['_rank']
            mp4 = d / f"{stem}.mp4"
            if not mp4.exists():
                src_file = ROOT / c["file_path"]
                try:                                   # свой слой: голос-контекст + подпись (правило оригинальности YouTube)
                    from clipper.layer import layered
                    lay = layered(con, c, lang) if platform != "tiktok" or True else None
                    if lay:
                        src_file = lay
                except Exception as e:
                    db.log(con, "warn", f"Слой оригинальности: #{c['id']} без слоя ({str(e)[:80]})", "originality")
                try:
                    os.link(src_file, mp4)
                except OSError:
                    shutil.copy2(src_file, mp4)
            (d / f"{stem}.txt").write_text(hype_pack(c, platform, conf, i), encoding="utf-8")
            cov = d / f"{stem}.jpg"                    # фирменная обложка рядом с роликом
            if not cov.exists():
                try:
                    from clipper import covers
                    src = (ROOT / c["file_path"]).parent / "cover_brand.jpg"
                    if not src.exists():
                        src = covers.make(con, c["id"])
                    if src:
                        shutil.copy2(src, cov)
                except Exception:
                    pass
            picked_total += 1
    (BASE / "ПРОЧИТАЙ.txt").write_text(
        "КАК РАБОТАТЬ (10–15 минут в день)\n\n"
        "1. Открой Пульт публикаций: http://127.0.0.1:8777 (вкладка «📤 Пульт публикаций»).\n"
        "2. Выбери площадку сверху (США TikTok / США Shorts / РУ TikTok / РУ Shorts), бери ролик №1.\n"
        "3. «📂 Показать файл» → перетащи видео в TikTok Studio / YouTube Studio.\n"
        "4. Кнопки «📋 Копировать» → вставь название, описание, теги, первый коммент.\n"
        "5. Опубликовал → «✅ Выложил». Всё, ролик уходит из очереди и больше не появится.\n\n"
        "Эти папки — то же самое, просто запасной вариант. В Telegram приходят те же карточки (❤ = выложил).\n"
        "Не больше 1 ролика в 2–3 часа на аккаунт. RU — только русский аккаунт, EN — только американский.\n",
        encoding="utf-8")
    return picked_total


def main():
    con = db.init()
    if not con.execute("SELECT 1 FROM agents WHERE id='tiktok-head'").fetchone():
        con.execute("INSERT INTO agents(id,name,title,dept,reports_to,runtime,model_tier,implemented,tools,kpis,created_at)"
                    " VALUES('tiktok-head','Главред','Head of TikTok & Shorts','Executive','ceo','local','fast',1,"
                    "'рейтинг вирусности','Просмотры на пост; доля залетевших',?)", (db.now(),))
        db.log(con, "hire", "Нанят Главред TikTok: отбирает лучшие клипы в папки «ВЫЛОЖИТЬ»", "tiktok-head")
        con.commit()
    while True:
        try:
            n = refresh(con, publish.cfg())
            con.execute("UPDATE agents SET status='Reviewing' WHERE id='tiktok-head'")
            con.commit()
            db.log(con, "curator", f"Главред обновил папки «ВЫЛОЖИТЬ»: {n} лучших клипов готовы к заливке", "tiktok-head")
            from clipper import copywriter, originality
            if originality.STATS["dup"] or originality.STATS["cap"]:
                db.log(con, "qc", f"Оригинальность: не пустила {originality.STATS['dup']} дублей одного момента и "
                                  f"{originality.STATS['cap']} лишних роликов одного стримера", "originality")
            if copywriter.WRITTEN:
                db.log(con, "copy", f"Копирайтер написал уникальные тексты для {len(copywriter.WRITTEN)} новых роликов: "
                                    f"#{', #'.join(map(str, copywriter.WRITTEN[:12]))}", "copywriter")
            originality.STATS.update(dup=0, cap=0)
            copywriter.WRITTEN.clear()
        except Exception as e:
            db.log(con, "error", f"Главред: {str(e)[:150]}", "tiktok-head")
        if "--once" in sys.argv:
            break
        time.sleep(900)


if __name__ == "__main__":
    main()
