"""Approve / export / quality gate for clips. Used by the clipper (auto mode) and by HQ (manual buttons)."""
import json
import shutil
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def cfg():
    return json.loads((ROOT / "clipper" / "config.json").read_text(encoding="utf-8"))


def campaign_for(c, login, source_id=None):
    for camp in c.get("campaigns", []):
        if not camp.get("active", True):
            continue
        if camp.get("type") == "vod":
            if (source_id or "").startswith("vodcamp:"):
                return camp
            continue
        if login in camp.get("streamers", []):
            return camp
    return None


LAUGH_CHAT = __import__("re").compile(r"KEKW|LUL|OMEGALUL|ICANT|xdd|KEK|LMAO|LOL\b|DEAD\b|💀|😂|🤣|😭|аха|хах|ору|ржу|угар|\){3,}", 2)
FUNNY_TALK = __import__("re").compile(r"\?|!|шутк|прикол|смешн|ахах|хаха|joke|funny|bro what|nah|wait what|ты чё|чё за", 2)


def funny_without_emotion(clip, render):
    """Criteria lead: a deadpan moment still goes if chat is clearly LAUGHING (not hinting) and enough people react,
    or the streamer delivers a punchline/banter (questions, exclamations, jokes in the transcript)."""
    top = clip.get("top_msgs") or "[]"
    top = __import__("json").loads(top) if isinstance(top, str) else top
    laugh_lines = sum(1 for t in top if LAUGH_CHAT.search(t))
    share = clip.get("hype") or 0
    users = clip.get("n_users") or 0
    if users >= 18 and (share >= 0.35 or laugh_lines >= 3):
        return True, "чат реально смеётся"
    talk = render.get("transcript") or clip.get("transcript") or ""
    if users >= 14 and len(FUNNY_TALK.findall(talk)) >= 4 and laugh_lines >= 2:
        return True, "смешной контекст / разговор"
    return False, "нет"


def quality_gate(clip, render, conf=None):
    """Returns (ok, reason). Rules a viewer/platform/campaign would reject a clip for."""
    conf = conf or cfg()
    q = conf.get("qc", {})
    words = render.get("words", 0)
    if render.get("real", 99) < (8 if (clip.get("source_id") or "").startswith("tw:") else q.get("min_sec", 15)):
        return False, f"слишком короткий ({render.get('real', 0):.0f} сек) — в буфере был разрыв"
    if words < q.get("min_words", 6):
        return False, f"мало речи ({words} слов) — скорее всего скучный момент"
    if (clip.get("n_users") or 0) < q.get("min_users", 12) and clip.get("source") != "audio":
        return False, f"реакция слабая: {clip.get('n_users')} зрителей"
    emo = (render.get("emotion") or {}).get("score")
    if emo is not None and not (clip.get("source_id") or "").startswith("tw:") and emo < q.get("min_emotion", 3.0):
        ok, why = funny_without_emotion(clip, render)
        if not ok:
            return False, f"стример почти не реагирует (эмоции {emo}/10) и чат не смеётся — сосредоточенная игра, не угар"
    camp = campaign_for(conf, clip["channel"], clip.get("source_id"))
    if camp and camp.get("require_cam", True) and render.get("layout") != "cam":
        return False, f"кампания {camp['name']}: стример должен быть в кадре, вебка не найдена"
    if q.get("require_cam_all") and render.get("layout") != "cam":
        return False, "нет вебки стримера в кадре"
    return True, "ok"


def export(con, cid, title=None, actor="owner"):
    from company import db
    c = dict(con.execute("SELECT * FROM clips WHERE id=?", (cid,)).fetchone())
    conf = cfg()
    if title:
        db.update(con, "clips", cid, title=title[:120])
    perm = next((x.get("permission") for x in conf["channels"] if x["login"] == c["channel"]), "unknown")
    if perm == "denied":
        return False, "стример запретил нарезки — публикация заблокирована"
    lang = c.get("lang") or "ru"
    out = ROOT / "exports" / lang / time.strftime("%Y-%m-%d") / f"{cid:05d}_{c['channel']}"
    out.mkdir(parents=True, exist_ok=True)
    dst = out / "clip.mp4"
    dst.unlink(missing_ok=True)
    try:
        import os
        os.link(ROOT / c["file_path"], dst)          # hard link: no second copy on disk
    except OSError:
        shutil.copy2(ROOT / c["file_path"], dst)
    if c.get("cover_path"):
        shutil.copy2(ROOT / c["cover_path"], out / "cover.jpg")
    t = title or c["title"]
    tag = c["channel"]
    camp = campaign_for(conf, tag, c.get("source_id"))
    ctags = (" " + camp["tags"]) if camp else ""
    if lang == "en":
        post = ["TITLE:", t, "", "YOUTUBE SHORTS DESCRIPTION:", t,
                f"Clip from {c['streamer']}'s stream: https://twitch.tv/{tag}", f"#shorts #{tag}{ctags} #twitch #clips", "",
                "TIKTOK CAPTION:", f"{t} | stream: twitch.tv/{tag}{ctags} #{tag} #twitch #fyp", ""]
        if camp:
            post += [f"CAMPAIGN: {camp['name']} — submit the posted link at {camp['url']}", ""]
    else:
        post = ["НАЗВАНИЕ:", t, "", "ОПИСАНИЕ (YouTube Shorts):", t,
                f"Момент со стрима {c['streamer']} — https://twitch.tv/{tag}", f"#shorts #{tag} #twitch #стрим #нарезки",
                "", "ПОДПИСЬ (TikTok):", f"{t} | стрим: twitch.tv/{tag} #{tag} #твич #стример #нарезкистримов #fyp", "",
                "В клипе есть реклама Playerok: при загрузке отметьте «Платная реклама» (YouTube) / «Раскрытие контента» (TikTok).",
                ""]
    post.append(f"Разрешение стримера / streamer permission: {perm}")
    (out / "post.txt").write_text("\n".join(post) + "\n", encoding="utf-8")
    db.update(con, "clips", cid, status="approved", decided_at=db.now(),
              export_dir=str(out.relative_to(ROOT)).replace("\\", "/"))
    db.log(con, "clip_approved", f"Клип #{cid} одобрен ({'автоматически, QC пройден' if actor != 'owner' else 'владельцем'})"
                                 f" → {out.relative_to(ROOT)}", actor if actor != "owner" else "owner")
    return True, str(out)


def backlog(con, older_sec=600):
    """Run the quality gate over clips still waiting for a manual decision (made before auto mode)."""
    import time as _t
    from clipper import editor
    conf = cfg()
    if not conf.get("auto_approve"):
        return 0
    n = 0
    for c in [dict(r) for r in con.execute("SELECT * FROM clips WHERE status='pending' AND file_path IS NOT NULL "
                                           "AND created_at < ?", (_t.time() - older_sec,))]:
        d = ROOT / c["file_path"]
        d = d.parent
        if c.get("lang", "ru") == "ru" and not (d / "adlabel.png").exists() and conf.get("ads", {}).get("ru"):
            continue                      # the banner batch will re-edit it first
        try:
            words = len(json.loads((d / "words.json").read_text(encoding="utf-8")))
        except Exception:
            words = 0
        raw = d / "raw.mp4"
        cam = editor.detect_facecam(raw, (c["clip_end"] - c["clip_start"])) if raw.exists() else None
        ok, why = quality_gate(c, {"words": words, "layout": "cam" if cam else "full"}, conf)
        from company import db
        if ok:
            export(con, c["id"], actor="clip-qa")
        else:
            db.update(con, "clips", c["id"], status="rejected", error="QC: " + why, decided_at=db.now())
            db.log(con, "qc_reject", f"Клип #{c['id']} отбракован контролем качества: {why}", "clip-qa")
        n += 1
    return n
