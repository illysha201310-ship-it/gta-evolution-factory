"""AI Company Dashboard server — stdlib only, binds to 127.0.0.1.
Every number it returns is a query over data/company.db. Nothing is synthesized.

python dashboard/server.py   ->  http://127.0.0.1:8777
"""
import json
import mimetypes
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db, pipeline  # noqa: E402

STATIC = Path(__file__).resolve().parent
PORT = 8777


def J(v):
    if isinstance(v, str):
        try:
            return json.loads(v)
        except (json.JSONDecodeError, TypeError):
            return v
    return v


def overview(con):
    one = lambda q, a=(): con.execute(q, a).fetchone()[0]
    m = con.execute("SELECT COALESCE(SUM(views),0) v, COALESCE(SUM(subs_gained),0) s, COALESCE(SUM(revenue_eur),0) r, "
                    "COUNT(*) n FROM metrics").fetchone()
    fin = con.execute("SELECT COALESCE(SUM(CASE WHEN kind='income' THEN amount_eur END),0) inc, "
                      "COALESCE(SUM(CASE WHEN kind='expense' THEN amount_eur END),0) exp FROM finance").fetchone()
    done = db.rows(con, "SELECT started_at, finished_at FROM tasks WHERE status='done' AND started_at IS NOT NULL")
    avg_task = sum(t["finished_at"] - t["started_at"] for t in done) / len(done) if done else None
    total_finished = one("SELECT COUNT(*) FROM tasks WHERE status IN ('done','failed')")
    return {
        "company": db.setting(con, "company_name"),
        "agents_total": one("SELECT COUNT(*) FROM agents"),
        "agents_implemented": one("SELECT COUNT(*) FROM agents WHERE implemented=1"),
        "agents_active": one("SELECT COUNT(*) FROM agents WHERE current_task_id IS NOT NULL"),
        "tasks": {s: one("SELECT COUNT(*) FROM tasks WHERE status=?", (s,))
                  for s in ("queued", "running", "done", "failed", "blocked", "waiting_approval")},
        "success_rate": (one("SELECT COUNT(*) FROM tasks WHERE status='done'") / total_finished) if total_finished else None,
        "avg_task_sec": avg_task,
        "first_try_rate": (one("SELECT COUNT(*) FROM tasks WHERE status='done' AND attempts<=1") /
                           max(1, one("SELECT COUNT(*) FROM tasks WHERE status='done'"))),
        "retries": one("SELECT COALESCE(SUM(attempts-1),0) FROM tasks WHERE attempts>1"),
        "failures_logged": one("SELECT COUNT(*) FROM events WHERE kind='task_failed'"),
        "projects": db.rows(con, "SELECT p.*, (SELECT COUNT(*) FROM tasks t WHERE t.project_id=p.id) total, "
                                 "(SELECT COUNT(*) FROM tasks t WHERE t.project_id=p.id AND t.status='done') done "
                                 "FROM projects p ORDER BY id DESC LIMIT 5"),
        "ideas": one("SELECT COUNT(*) FROM ideas"), "scripts": one("SELECT COUNT(*) FROM scripts"),
        "videos": one("SELECT COUNT(*) FROM videos"), "videos_ready": one("SELECT COUNT(*) FROM videos WHERE stage IN ('ready','published')"),
        "published": one("SELECT COUNT(*) FROM videos WHERE stage='published'"),
        "views": m["v"], "subs": m["s"], "metric_rows": m["n"], "platform_revenue": m["r"],
        "income": fin["inc"], "expense": fin["exp"],
        "llm_cost_usd": one("SELECT COALESCE(SUM(cost_usd),0) FROM tasks"),
        "tokens": one("SELECT COALESCE(SUM(tokens),0) FROM tasks"),
        "pending_approvals": one("SELECT COUNT(*) FROM approvals WHERE status='pending'"),
        "knowledge": one("SELECT COUNT(*) FROM knowledge WHERE kind!='asset'"),
        "kill_switch": db.setting(con, "kill_switch"),
        "runtime_health": J(db.setting(con, "runtime_health", "{}")),
        "server_time": time.time(),
    }


def agents(con):
    out = db.rows(con, "SELECT a.*, t.title current_task, t.kind current_kind, t.started_at current_started "
                       "FROM agents a LEFT JOIN tasks t ON t.id=a.current_task_id ORDER BY a.rowid")
    stats = {r["agent_id"]: r for r in db.rows(con,
             "SELECT agent_id, SUM(status='done') done, SUM(status='failed') failed, SUM(status='queued') queued, "
             "AVG(CASE WHEN status='done' THEN finished_at-started_at END) avg_sec, SUM(cost_usd) cost "
             "FROM tasks GROUP BY agent_id")}
    contrib = {r["agent_id"]: r["n"] for r in db.rows(con, "SELECT agent_id, COUNT(*) n FROM knowledge GROUP BY agent_id")}
    ideas = {r["agent_id"]: r for r in db.rows(con, "SELECT agent_id, COUNT(*) n, SUM(status IN ('approved','produced')) ok "
                                                   "FROM ideas GROUP BY agent_id")}
    pv = {r["agent_id"]: r["v"] for r in db.rows(con, "SELECT agent_id, MAX(version) v FROM agent_prompts WHERE status='active' GROUP BY agent_id")}
    for a in out:
        s = stats.get(a["id"], {})
        a.update(done=s.get("done") or 0, failed=s.get("failed") or 0, queued=s.get("queued") or 0,
                 avg_sec=s.get("avg_sec"), cost=s.get("cost") or 0, knowledge=contrib.get(a["id"], 0),
                 ideas=(ideas.get(a["id"]) or {}).get("n", 0), ideas_ok=(ideas.get(a["id"]) or {}).get("ok", 0),
                 prompt_version=pv.get(a["id"], 0))
        if not a["implemented"]:
            a["status"] = "Vacant"
    return out


def agent_detail(con, aid):
    a = next((x for x in agents(con) if x["id"] == aid), None)
    if not a:
        return None
    a["prompts"] = db.rows(con, "SELECT id,version,status,reason,author,created_at,content FROM agent_prompts WHERE agent_id=? ORDER BY version DESC", (aid,))
    a["history"] = db.rows(con, "SELECT id,title,kind,status,started_at,finished_at,runtime_used,error FROM tasks WHERE agent_id=? ORDER BY id DESC LIMIT 30", (aid,))
    a["events"] = db.rows(con, "SELECT * FROM events WHERE agent_id=? ORDER BY id DESC LIMIT 30", (aid,))
    return a


def tasks(con):
    ts = db.rows(con, "SELECT t.id,t.project_id,t.title,t.kind,t.agent_id,t.status,t.priority,t.depends_on,t.created_by,"
                      "t.created_at,t.started_at,t.finished_at,t.due_at,t.runtime_used,t.cost_usd,t.error,"
                      "substr(t.output,1,400) output_preview, a.name agent_name, a.dept FROM tasks t "
                      "LEFT JOIN agents a ON a.id=t.agent_id ORDER BY t.id")
    for t in ts:
        t["depends_on"] = J(t["depends_on"])
    return ts


def task_detail(con, tid):
    t = con.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
    return dict(t) if t else None


def content(con):
    ideas = db.rows(con, "SELECT * FROM ideas ORDER BY total DESC")
    for i in ideas:
        i["scores"] = J(i["scores"])
    scripts = db.rows(con, "SELECT s.*, i.title idea_title FROM scripts s LEFT JOIN ideas i ON i.id=s.idea_id ORDER BY s.id DESC")
    for s in scripts:
        s["content"] = J(s["content"])
    vids = db.rows(con, "SELECT * FROM videos ORDER BY id DESC")
    for v in vids:
        for k in ("edl", "qa", "packages", "published"):
            v[k] = J(v[k])
        if v["file_path"]:
            p = Path(v["file_path"])
            rel = p.relative_to(ROOT) if p.is_absolute() else p
            v["url"] = "/files/" + str(rel).replace("\\", "/")
            v["cover_url"] = "/files/" + str(rel.parent / "cover.jpg").replace("\\", "/")
    return {"ideas": ideas, "scripts": scripts, "videos": vids}


def analytics(con):
    return {
        "rows": db.rows(con, "SELECT * FROM metrics ORDER BY date"),
        "by_platform": db.rows(con, "SELECT platform, SUM(views) views, AVG(avg_view_sec) avg_view, AVG(retention_pct) retention, "
                                    "AVG(completion_pct) completion, SUM(subs_gained) subs, SUM(likes+comments+shares) engagement "
                                    "FROM metrics GROUP BY platform"),
        "by_rubric": db.rows(con, "SELECT i.rubric, COUNT(DISTINCT v.id) videos, SUM(m.views) views, AVG(m.retention_pct) retention "
                                  "FROM metrics m JOIN videos v ON v.id=m.video_id JOIN ideas i ON i.id=v.idea_id GROUP BY i.rubric"),
        "experiments": db.rows(con, "SELECT * FROM experiments ORDER BY id DESC"),
    }


def kpis(con):
    one = lambda q: con.execute(q).fetchone()[0]
    vids = one("SELECT COUNT(*) FROM videos WHERE is_test=0")
    qa_total = db.rows(con, "SELECT qa FROM videos WHERE qa IS NOT NULL")
    qa_pass = sum(1 for r in qa_total if (J(r["qa"]) or {}).get("tech_pass"))
    m = con.execute("SELECT SUM(views) v, AVG(retention_pct) r, AVG(completion_pct) c, SUM(subs_gained) s, "
                    "SUM(likes+comments+shares) e, SUM(revenue_eur) rev FROM metrics").fetchone()
    exp = one("SELECT COALESCE(SUM(amount_eur),0) FROM finance WHERE kind='expense'")
    inc = one("SELECT COALESCE(SUM(amount_eur),0) FROM finance WHERE kind='income'")
    return [
        {"k": "Произведено роликов (не тестовых)", "v": vids},
        {"k": "Доля роликов, прошедших техконтроль", "v": f"{qa_pass}/{len(qa_total)}" if qa_total else None},
        {"k": "Просмотры", "v": m["v"]}, {"k": "Среднее удержание, %", "v": m["r"]}, {"k": "Досмотры, %", "v": m["c"]},
        {"k": "Подписки", "v": m["s"]}, {"k": "Вовлечённость (лайки+комм.+репосты)", "v": m["e"]},
        {"k": "Доход на 1000 просмотров, €", "v": round(m["rev"] / m["v"] * 1000, 3) if m["v"] and m["rev"] else None},
        {"k": "Прибыль, €", "v": round(inc - exp, 2) if (inc or exp) else None},
    ]


def knowledge(con):
    ks = db.rows(con, "SELECT k.*, a.name agent_name FROM knowledge k LEFT JOIN agents a ON a.id=k.agent_id ORDER BY k.id DESC")
    for k in ks:
        k["sources"] = J(k["sources"])
    return ks


def finance(con):
    return {"rows": db.rows(con, "SELECT * FROM finance ORDER BY date DESC, id DESC"),
            "llm": db.rows(con, "SELECT runtime_used, COUNT(*) n, SUM(cost_usd) cost, SUM(tokens) tokens FROM tasks "
                                "WHERE runtime_used IS NOT NULL GROUP BY runtime_used"),
            "budget": {"monthly_usd": db.setting(con, "monthly_budget_usd"), "spent_usd": db.setting(con, "spent_this_month_usd")},
            "forecast": J(db.setting(con, "finance_forecast", "null"))}


def strategy(con):
    ms = db.rows(con, "SELECT * FROM meetings ORDER BY id DESC")
    for m in ms:
        m["participants"], m["decisions"] = J(m["participants"]), J(m["decisions"])
    aps = db.rows(con, "SELECT * FROM approvals ORDER BY status='pending' DESC, id DESC")
    return {"meetings": ms, "approvals": aps, "experiments": db.rows(con, "SELECT * FROM experiments ORDER BY id DESC"),
            "tools": db.rows(con, "SELECT * FROM tools ORDER BY id DESC")}


def clips(con):
    st = J(db.setting(con, "clipper_state")) or {}
    alive = bool(st) and time.time() - st.get("ts", 0) < 20
    since = time.time() - 3 * 3600
    stats = {}
    for r in db.rows(con, "SELECT * FROM chat_stats WHERE minute>? ORDER BY minute", (since,)):
        stats.setdefault(r["channel"], []).append([r["minute"], r["msgs"], r["peak_score"]])
    cl = db.rows(con, "SELECT * FROM clips ORDER BY id DESC LIMIT 200")
    for c in cl:
        c["top_msgs"] = J(c["top_msgs"]) or []
    counts = {r["status"]: r["n"] for r in db.rows(con, "SELECT status, COUNT(*) n FROM clips GROUP BY status")}
    conf = json.loads((ROOT / "clipper" / "config.json").read_text(encoding="utf-8"))
    camps = conf.get("campaigns", [])
    for c in cl:
        c["campaign"] = next((k["name"] for k in camps if c["channel"] in k.get("streamers", [])), None)
    # Главред: where each approved clip goes + its ready posting pack (title / description / tags / first comment)
    try:
        import re as _re
        from clipper import curator
        placed = {}
        for f in (ROOT / "ВЫЛОЖИТЬ").glob("*/*.txt"):
            m = _re.search(r"#(\d+)$", f.stem)
            if m and not f.parent.name.startswith(("✅", "0")):
                placed[int(m.group(1))] = (f.parent.name, f)
        label = {"🇷🇺 RU — TikTok": "🇷🇺 РУ TikTok", "🇷🇺 RU — YouTube Shorts": "🇷🇺 РУ YouTube Shorts",
                 "🇺🇸 EN — TikTok": "🇺🇸 ШТАТЫ TikTok", "🇺🇸 EN — YouTube Shorts": "🇺🇸 ШТАТЫ YouTube Shorts"}
        for c in cl:
            if c["status"] != "approved":
                continue
            lang = c.get("lang") or "ru"
            if c["id"] in placed:
                folder, f = placed[c["id"]]
                c["post_to"], c["pack"], c["queued"] = label.get(folder, folder), f.read_text(encoding="utf-8"), True
            else:
                # not in today's top: short punchy clips -> TikTok, longer story clips -> YouTube Shorts
                plat = "tiktok" if (c.get("duration") or 30) <= 32 else "shorts"
                cc = dict(c, top_msgs=json.dumps(c["top_msgs"]))
                cc["vs"] = curator.viral_score(cc, conf)
                c["post_to"] = label[curator.FOLDERS[(lang, plat)]]
                c["pack"], c["queued"] = curator.hype_pack(cc, plat, conf, 0), False
    except Exception as e:  # never break the dashboard because of the pack
        for c in cl:
            c.setdefault("pack_err", str(e)[:100])
    return {"running": alive, "state": st, "stats": stats, "clips": cl, "counts": counts, "campaigns": camps,
            "auto": conf.get("auto_approve", False)}


def decide_clip(con, cid, action, title=None):
    import shutil
    c = con.execute("SELECT * FROM clips WHERE id=?", (cid,)).fetchone()
    if not c:
        return False, "клип не найден"
    if title:
        db.update(con, "clips", cid, title=title[:120])
    if action == "reject":
        db.update(con, "clips", cid, status="rejected", decided_at=db.now())
        db.log(con, "owner_decision", f"Клип #{cid} отклонён владельцем", "owner")
        return True, "отклонён"
    if action == "published":
        db.update(con, "clips", cid, status="published", decided_at=db.now())
        db.log(con, "owner_decision", f"Клип #{cid} отмечен как опубликованный", "owner")
        return True, "опубликован"
    if action != "approve":
        return False, "неизвестное действие"
    if c["status"] not in ("pending", "approved", "rejected"):
        return False, f"клип в статусе {c['status']}"
    from clipper.publish import export
    return export(con, cid, title)



POST_ORDER = [("en", "tiktok"), ("en", "shorts"), ("ru", "tiktok"), ("ru", "shorts")]
POST_LABEL = {("en", "tiktok"): "🇺🇸 США · TikTok", ("en", "shorts"): "🇺🇸 США · YouTube Shorts",
              ("ru", "tiktok"): "🇷🇺 РУ · TikTok", ("ru", "shorts"): "🇷🇺 РУ · YouTube Shorts"}


def post_queue(con):
    """Пульт публикаций: everything the owner needs to post, in order, per platform. One place, no folders/Telegram."""
    import re as _re
    from clipper import copywriter, curator, publish
    conf = publish.cfg()
    out = []
    for key in POST_ORDER:
        folder = curator.FOLDERS[key]
        d = ROOT / "ВЫЛОЖИТЬ" / folder
        items = []
        for f in sorted(d.glob("*.mp4")) if d.exists() else []:
            m = _re.search(r"#(\d+)$", f.stem)
            if not m:
                continue
            row = con.execute("SELECT * FROM clips WHERE id=?", (int(m.group(1)),)).fetchone()
            if not row:
                continue
            c = dict(row)
            cp = copywriter.get(con, c, key[1])
            camp = publish.campaign_for(conf, c["channel"], c.get("source_id")) or curator.music_campaign(c, conf)
            seen, tags = set(), []
            for t in (camp["tags"].split() if camp else []) + ["#" + x.lstrip("#") for x in cp.get("tags", [])] + \
                    ([] if key[1] == "tiktok" else ["#shorts"]):
                if t.lower() not in seen:
                    seen.add(t.lower())
                    tags.append(t)
            en = key[0] == "en"
            credit = (f"Credit: {c['streamer']} (Twitch: {c['channel']})" if en
                      else f"Момент со стрима: {c['streamer']} (Twitch: {c['channel']})")
            if key[1] == "tiktok":
                fields = [("Описание (всё сразу)", f"{cp['title']}\n{cp['desc']}\n\n{' '.join(tags)}")]
            else:
                t = cp["title"] if "#shorts" in cp["title"] else cp["title"] + " #shorts"
                desc = cp["desc"] if "Twitch:" in cp["desc"] else f"{cp['desc']}\n{credit}"
                fields = [("Название", t), ("Описание", f"{desc}\n\n{' '.join(tags)}"),
                          ("Теги (поле «Теги»)", ", ".join(dict.fromkeys([x.lstrip('#').lower() for x in cp.get('tags', [])
                                                                          if x.lower() != 'shorts'] + ["gta 6", c["streamer"].lower()])))]
            fields.append(("Первый комментарий (закрепить)", cp.get("comment") or ""))
            notes = []
            if camp:
                notes.append(f"💰 Платная кампания {camp['name']}: после публикации сдай ссылку → {camp['url']}")
            elif not en:
                notes.append("⚠ В ролике реклама Playerok: включи «Раскрытие контента → Реклама бренда»" if key[1] == "tiktok"
                             else "⚠ В ролике реклама Playerok: включи «Платная реклама»")
            items.append({"id": c["id"], "streamer": c["streamer"], "file": str(f.relative_to(ROOT)).replace("\\", "/"),
                          "folder": folder, "fields": fields, "notes": notes, "dur": round(c.get("duration") or 0)})
        out.append({"key": "_".join(key), "label": POST_LABEL[key], "time": curator.BEST_TIME[key[0]], "items": items})
    done = con.execute("SELECT COUNT(*) FROM clips WHERE status='published' AND decided_at>?", (time.time() - 86400,)).fetchone()[0]
    return {"platforms": out, "posted_24h": done}



CH_MGR = {"en2": "mgr-cwc", "en": "mgr-cwc-fun", "obscura": "mgr-obscura"}


def channels_view(con):
    """«Мои каналы»: one card per connected YouTube channel with its manager agent, numbers, what waits, recent videos."""
    info = J(db.setting(con, "yt_channels_info")) or {}
    qmap = J(db.setting(con, "yt_channels")) or {}
    out = []
    for p in sorted((ROOT / "data").glob("yt_token_*.json")):
        slot = p.stem.replace("yt_token_", "")
        stats = J(db.setting(con, f"yt_stats_{slot}")) or []
        up = J(db.setting(con, f"yt_uploaded_{slot}")) or {}
        ours = set(up.values())
        pub = [v for v in stats if v["status"] == "public"]
        drafts = [v for v in stats if v["status"] != "public" and v["id"] in ours]
        mgr = CH_MGR.get(slot, "channel-manager")
        a = con.execute("SELECT name, status FROM agents WHERE id=?", (mgr,)).fetchone()
        ev = db.rows(con, "SELECT ts, message FROM events WHERE agent_id IN (?, 'channel-manager', 'youtube-agent') "
                          "AND message LIKE ? ORDER BY id DESC LIMIT 6", (mgr, f"%{(info.get(slot) or {}).get('title', slot)}%"))
        out.append({"slot": slot, "title": (info.get(slot) or {}).get("title", slot), "subs": (info.get(slot) or {}).get("subs", 0),
                    "queue": {"en": "США Shorts", "ru": "РУ Shorts"}.get(qmap.get(slot)) or "без очереди (только аналитика)",
                    "manager": dict(a) if a else {"name": "Менеджер каналов", "status": "Working"},
                    "views": sum(v["views"] for v in pub), "published": len(pub), "drafts": [
                        {"title": v["title"], "url": f"https://studio.youtube.com/video/{v['id']}/edit"} for v in drafts],
                    "recent": sorted(pub, key=lambda v: v.get("at", ""), reverse=True)[:6], "events": ev})
    return {"channels": out}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        p = u.path
        q = parse_qs(u.query)
        con = db.connect()
        try:
            routes = {"/api/overview": overview, "/api/agents": agents, "/api/tasks": tasks, "/api/content": content,
                      "/api/analytics": analytics, "/api/knowledge": knowledge, "/api/finance": finance,
                      "/api/strategy": strategy, "/api/kpis": kpis, "/api/clips": clips, "/api/post": post_queue,
                      "/api/channels": channels_view}
            if p == "/api/empire":
                import empire_api
                return self._send(200, empire_api.empire(con))
            if p in routes:
                return self._send(200, routes[p](con))
            if p == "/api/events":
                since = int(q.get("since", ["0"])[0])
                return self._send(200, db.rows(con, "SELECT e.*, a.name agent_name, a.dept FROM events e LEFT JOIN agents a "
                                                    "ON a.id=e.agent_id WHERE e.id>? ORDER BY e.id DESC LIMIT 300", (since,)))
            if p.startswith("/api/agent/"):
                return self._send(200, agent_detail(con, unquote(p.split("/")[-1])))
            if p.startswith("/api/task/"):
                return self._send(200, task_detail(con, int(p.split("/")[-1])))
            if p == "/o":
                import os
                import subprocess
                url = q.get("u", [""])[0]
                if url.startswith(("https://studio.youtube.com/", "https://www.youtube.com/", "https://youtu.be/",
                                   "https://www.tiktok.com/", "https://contentrewards.com/")):
                    opera = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Opera GX" / "opera.exe"
                    subprocess.Popen([str(opera), url] if opera.exists() else ["cmd", "/c", "start", "", url])
                    page = ("<meta charset=utf-8><body style='font:16px Arial;background:#111;color:#eee;padding:40px'>"
                            "✅ Открыто в Opera GX. Эту вкладку можно закрыть.<script>setTimeout(()=>window.close(),800)</script>")
                    return self._send(200, page.encode(), "text/html; charset=utf-8")
                return self._send(400, {"error": "link not allowed"})
            if p.startswith("/files/"):
                f = (ROOT / unquote(p[7:])).resolve()
                if ROOT not in f.parents or not f.is_file() or f.suffix.lower() not in (".mp4", ".jpg", ".png", ".md"):
                    return self._send(404, {"error": "not found"})
                return self._serve_file(f)
            f = (STATIC / (p.lstrip("/") or "index.html")).resolve()
            if STATIC in f.parents and f.is_file():
                return self._send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")
            return self._send(404, {"error": "not found"})
        finally:
            con.close()

    def _serve_file(self, f):
        size = f.stat().st_size
        rng = self.headers.get("Range")
        ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if rng and rng.startswith("bytes="):
            a, _, b = rng[6:].partition("-")
            start = int(a or 0)
            end = int(b) if b else size - 1
            with open(f, "rb") as fh:
                fh.seek(start)
                data = fh.read(end - start + 1)
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            data = f.read_bytes()
            self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        # Only the owner, from this machine (server binds to 127.0.0.1), can decide.
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        p = urlparse(self.path).path
        con = db.connect()
        try:
            if p.startswith("/api/approval/"):
                from company_cli import decide
                ok, msg = decide(con, int(p.split("/")[-1]), bool(body.get("approve")), body.get("note", ""))
                return self._send(200 if ok else 400, {"ok": ok, "msg": msg})
            if p.startswith("/api/clip/"):
                ok, msg = decide_clip(con, int(p.split("/")[-1]), body.get("action"), body.get("title"))
                return self._send(200 if ok else 400, {"ok": ok, "msg": msg})
            if p.startswith("/api/posted/"):
                from clipper.tg_assistant import mark_posted
                mark_posted(con, int(p.split("/")[-1]), body.get("folder", ""))
                return self._send(200, {"ok": True})
            if p.startswith("/api/reveal/"):
                import subprocess
                f = (ROOT / body.get("file", "")).resolve()
                if ROOT in f.parents and f.is_file():
                    subprocess.Popen(["explorer", "/select,", str(f)])
                return self._send(200, {"ok": True})
            if p == "/api/chat":
                import empire_api
                return self._send(200, empire_api.chat(con, body.get("text", "")))
            if p == "/api/kill":
                db.set_setting(con, "kill_switch", "on" if body.get("on") else "off")
                db.log(con, "owner_decision", f"Kill switch: {'on' if body.get('on') else 'off'}", "owner")
                return self._send(200, {"ok": True})
            if p == "/api/cycle":
                pid, ids = pipeline.create_cycle(con, body["title"], body.get("brief", ""))
                return self._send(200, {"ok": True, "project_id": pid, "tasks": len(ids)})
            if p == "/api/task":
                tid = db.insert(con, "tasks", title=body["title"], agent_id=body["agent_id"], kind=body.get("kind", "plan"),
                                input=body.get("input", ""), priority=int(body.get("priority", 3)), depends_on=[], created_by="owner")
                db.log(con, "task_created", f"Владелец поставил задачу #{tid} → {body['agent_id']}: {body['title']}", "owner", tid)
                return self._send(200, {"ok": True, "id": tid})
            return self._send(404, {"error": "not found"})
        except Exception as e:
            return self._send(400, {"ok": False, "msg": str(e)})
        finally:
            con.close()


def main():
    import importlib.util
    spec = importlib.util.spec_from_file_location("company_cli", ROOT / "company.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    sys.modules["company_cli"] = mod
    db.init().close()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    print(f"GTA Evolution HQ: http://127.0.0.1:{PORT}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
