"""GTA Evolution — company control CLI.

  python company.py init                      create DB, hire agents
  python company.py status                    overview
  python company.py cycle "title" "brief"     start a production cycle (task DAG)
  python company.py run [--loop]              orchestrator: execute runnable tasks via runtimes
  python company.py health                    check model runtimes for real
  python company.py approvals                 list pending approvals
  python company.py approve ID [note] / reject ID [note]
  python company.py metrics FILE.csv          import real platform metrics (video_id,platform,date,views,...)
  python company.py expense EUR "category" "note"   /  income EUR "category" "note"
  python company.py backup                    snapshot DB + prompts
  python company.py kill on|off               emergency stop for all agents
  python company.py registry                  regenerate docs/AGENT_REGISTRY.md from the live DB
Session runtime (an interactive Claude Code session acting as the model):
  python company.py next | prompt ID | start ID | complete ID FILE [runtime-label] | fail ID "msg"
"""
import csv
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

from company import db, orchestrator, pipeline, roster  # noqa: E402


def cmd_init(_):
    con = db.init()
    roster.seed(con)
    for d in ("media/inbox", "media/library", "output", "workspace", "backups"):
        (ROOT / d).mkdir(parents=True, exist_ok=True)
    n = con.execute("SELECT COUNT(*) c FROM agents").fetchone()["c"]
    print(f"OK: база {db.DB_PATH}, агентов: {n}")


def cmd_status(_):
    con = db.connect()
    c = lambda q: con.execute(q).fetchone()[0]
    print(f"Агентов: {c('SELECT COUNT(*) FROM agents')} (подключено {c('SELECT COUNT(*) FROM agents WHERE implemented=1')})")
    for st in ("queued", "running", "done", "failed", "blocked"):
        print(f"  задач {st}: {c(f'SELECT COUNT(*) FROM tasks WHERE status=' + repr(st))}")
    print(f"Идей: {c('SELECT COUNT(*) FROM ideas')}, сценариев: {c('SELECT COUNT(*) FROM scripts')}, видео: {c('SELECT COUNT(*) FROM videos')}")
    pending = c("SELECT COUNT(*) FROM approvals WHERE status='pending'")
    print(f"Ожидают одобрения: {pending}")
    print(f"Kill switch: {db.setting(con, 'kill_switch')}")


def cmd_cycle(a):
    con = db.connect()
    pid, ids = pipeline.create_cycle(con, a[0], a[1] if len(a) > 1 else "")
    print(f"Проект #{pid}, задач: {len(ids)}")


def cmd_run(a):
    orchestrator.run(loop="--loop" in a)


def cmd_health(_):
    from company.runtimes import health
    con = db.connect()
    h = health()
    db.set_setting(con, "runtime_health", json.dumps({**h, "checked_at": time.time()}))
    db.log(con, "system", f"Проверка рантаймов: {json.dumps(h, ensure_ascii=False)}", "technical-architect")
    print(json.dumps(h, ensure_ascii=False, indent=2))


def cmd_approvals(_):
    con = db.connect()
    for r in db.rows(con, "SELECT * FROM approvals WHERE status='pending' ORDER BY id"):
        print(f"#{r['id']} [{r['kind']}] {r['title']} — от {r['requested_by']}\n    {str(r['details'])[:300]}")


def decide(con, aid, approve, note=""):
    ap = con.execute("SELECT * FROM approvals WHERE id=?", (aid,)).fetchone()
    if not ap or ap["status"] != "pending":
        return False, "заявка не найдена или уже решена"
    payload = json.loads(ap["payload"] or "null") or {}
    if approve and ap["kind"] == "prompt_change":
        p = con.execute("SELECT * FROM agent_prompts WHERE id=?", (payload["prompt_id"],)).fetchone()
        con.execute("UPDATE agent_prompts SET status='archived' WHERE agent_id=? AND status='active'", (p["agent_id"],))
        con.execute("UPDATE agent_prompts SET status='active' WHERE id=?", (p["id"],))
    elif not approve and ap["kind"] == "prompt_change":
        con.execute("UPDATE agent_prompts SET status='rejected' WHERE id=?", (payload.get("prompt_id"),))
    if ap["kind"] == "publish" and payload.get("video_id"):
        db.update(con, "videos", int(payload["video_id"]), stage="ready" if approve else "rejected")
    con.execute("UPDATE approvals SET status=?, decision_note=?, decided_at=? WHERE id=?",
                ("approved" if approve else "rejected", note, db.now(), aid))
    con.commit()
    db.log(con, "owner_decision", f"Владелец {'одобрил' if approve else 'отклонил'} заявку #{aid}: {ap['title']}", "owner")
    return True, "ok"


def cmd_approve(a):
    print(decide(db.connect(), int(a[0]), True, " ".join(a[1:])))


def cmd_reject(a):
    print(decide(db.connect(), int(a[0]), False, " ".join(a[1:])))


def cmd_rollback(a):
    """rollback AGENT_ID VERSION — re-activate an older instruction version."""
    con = db.connect()
    con.execute("UPDATE agent_prompts SET status='archived' WHERE agent_id=? AND status='active'", (a[0],))
    con.execute("UPDATE agent_prompts SET status='active' WHERE agent_id=? AND version=?", (a[0], int(a[1])))
    con.commit()
    db.log(con, "owner_decision", f"Откат инструкций {a[0]} к v{a[1]}", "owner")
    print("ok")


def cmd_metrics(a):
    con = db.connect()
    n = 0
    with open(a[0], encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            db.insert(con, "metrics", video_id=int(r.get("video_id") or 0) or None, platform=r["platform"], date=r["date"],
                      views=int(r.get("views") or 0), avg_view_sec=float(r.get("avg_view_sec") or 0),
                      retention_pct=float(r.get("retention_pct") or 0), completion_pct=float(r.get("completion_pct") or 0),
                      subs_gained=int(r.get("subs_gained") or 0), likes=int(r.get("likes") or 0),
                      comments=int(r.get("comments") or 0), shares=int(r.get("shares") or 0),
                      revenue_eur=float(r.get("revenue_eur") or 0), source=f"import:{Path(a[0]).name}")
            n += 1
    db.log(con, "metrics", f"Импортировано {n} строк реальных метрик из {Path(a[0]).name}", "head-of-analytics")
    print(n)


def _money(kind, a):
    con = db.connect()
    db.insert(con, "finance", date=time.strftime("%Y-%m-%d"), kind=kind, amount_eur=float(a[0]),
              category=a[1] if len(a) > 1 else "", note=a[2] if len(a) > 2 else "", source="owner")
    db.log(con, "finance", f"{'Доход' if kind == 'income' else 'Расход'}: €{a[0]} ({a[1] if len(a) > 1 else ''})", "revenue-analyst")


def cmd_backup(_):
    dst = ROOT / "backups" / time.strftime("%Y%m%d-%H%M%S")
    dst.mkdir(parents=True)
    src = db.connect()
    bk = __import__("sqlite3").connect(dst / "company.db")
    src.backup(bk)
    bk.close()
    print(f"backup: {dst}")


def cmd_kill(a):
    con = db.connect()
    db.set_setting(con, "kill_switch", a[0])
    db.log(con, "owner_decision", f"Kill switch: {a[0]}", "owner")


def cmd_registry(_):
    con = db.connect()
    out = ["# AGENT REGISTRY (сгенерировано из живой базы)\n",
           "Статус «подключён» = агент реально исполняется (LLM-рантайм или локальный код). "
           "«ожидает» = должность определена, но ей пока нечем работать (нет аккаунтов/данных).\n"]
    for dept in roster.DEPTS:
        out.append(f"\n## {dept}\n\n| ID | Имя | Должность | Исполнение | Модель | Статус | Инструменты | KPI | Инструкции |\n|---|---|---|---|---|---|---|---|---|")
        for r in db.rows(con, "SELECT * FROM agents WHERE dept=? ORDER BY rowid", (dept,)):
            v = con.execute("SELECT MAX(version) v FROM agent_prompts WHERE agent_id=? AND status='active'", (r["id"],)).fetchone()["v"]
            out.append(f"| `{r['id']}` | {r['name']} | {r['title']} | {r['runtime']} | {r['model_tier']} | "
                       f"{'подключён' if r['implemented'] else 'ожидает'} | {r['tools'] or '—'} | {r['kpis']} | v{v} |")
    out.append("\n\nПолные тексты инструкций: таблица `agent_prompts` (версии, автор, причина) и вкладка AI Employees в дашборде.\n")
    (ROOT / "docs" / "AGENT_REGISTRY.md").write_text("\n".join(out), encoding="utf-8")
    print("docs/AGENT_REGISTRY.md updated")


# ------------- session runtime: an interactive Claude session executes tasks itself

def cmd_next(_):
    con = db.connect()
    for t in orchestrator.runnable(con, 20):
        print(f"#{t['id']} {t['agent_id']:22s} {t['kind']:14s} {t['title']}")


def cmd_prompt(a):
    con = db.connect()
    t = dict(con.execute("SELECT * FROM tasks WHERE id=?", (int(a[0]),)).fetchone())
    ag = dict(con.execute("SELECT * FROM agents WHERE id=?", (t["agent_id"],)).fetchone())
    p = orchestrator.build_prompt(con, t, ag)
    out = ROOT / "workspace" / f"prompt_{t['id']}.md"
    out.write_text(p, encoding="utf-8")
    print(out)


def cmd_start(a):
    con = db.connect()
    tid = int(a[0])
    t = con.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
    status = orchestrator.STATUS_BY_KIND.get(t["kind"], "Working")
    db.update(con, "tasks", tid, status="running", started_at=db.now(), attempts=t["attempts"] + 1)
    con.execute("UPDATE agents SET status=?, current_task_id=? WHERE id=?", (status, tid, t["agent_id"]))
    con.commit()
    name = con.execute("SELECT name FROM agents WHERE id=?", (t["agent_id"],)).fetchone()["name"]
    db.log(con, "task_started", f"{name} начал: {t['title']}", t["agent_id"], tid)


def cmd_complete(a):
    con = db.connect()
    tid = int(a[0])
    text = Path(a[1]).read_text(encoding="utf-8")
    label = a[2] if len(a) > 2 else "claude-code-session"
    t = dict(con.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone())
    applied = orchestrator.apply_actions(con, t, t["agent_id"], text)
    db.update(con, "tasks", tid, status="done", output=text, finished_at=db.now(), runtime_used=label)
    con.execute("UPDATE agents SET status='Waiting', current_task_id=NULL WHERE id=?", (t["agent_id"],))
    con.commit()
    name = con.execute("SELECT name FROM agents WHERE id=?", (t["agent_id"],)).fetchone()["name"]
    db.log(con, "task_done", f"{name} завершил: {t['title']} ({len(applied)} действий)", t["agent_id"], tid)
    print(f"done, actions applied: {len(applied)}")


def cmd_fail(a):
    con = db.connect()
    tid = int(a[0])
    t = con.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
    db.update(con, "tasks", tid, status="failed", error=a[1], finished_at=db.now())
    con.execute("UPDATE agents SET status='Waiting', current_task_id=NULL WHERE id=?", (t["agent_id"],))
    con.commit()
    db.log(con, "task_failed", f"Задача #{tid} провалена: {a[1]}", t["agent_id"], tid)


def cmd_local(a):
    """Execute one local-runtime task now (render, qa_tech...)."""
    orchestrator.execute(int(a[0]))
    con = db.connect()
    t = con.execute("SELECT status, error FROM tasks WHERE id=?", (int(a[0]),)).fetchone()
    print(t["status"], (t["error"] or "")[:500])


CMDS = {k[4:]: v for k, v in globals().items() if k.startswith("cmd_")}
CMDS["expense"] = lambda a: _money("expense", a)
CMDS["income"] = lambda a: _money("income", a)

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in CMDS:
        print(__doc__)
        sys.exit(0)
    CMDS[sys.argv[1]](sys.argv[2:])
