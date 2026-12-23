"""Orchestrator: the COO's engine.

Loop: pick runnable tasks (deps done, agent free, kill switch off) ->
build the agent's prompt (versioned instructions + company memory + upstream
results) -> run on a runtime (LLM) or a local handler (code) -> parse the
agent's ACTIONS block -> apply each action through the permission gate ->
record everything as events. No step is simulated: an agent's status only
changes when a real run starts or ends.
"""
import json
import re
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

from . import db
from .permissions import check_action
from .runtimes import RUNTIMES

STATUS_BY_KIND = {
    "research": "Researching", "trend_scan": "Researching", "competitor": "Researching",
    "ideas": "Planning", "select": "Reviewing", "strategy": "Planning", "plan": "Planning",
    "script": "Writing", "story": "Writing", "package": "Writing", "localize": "Writing",
    "assets": "Working", "render": "Editing", "motion": "Editing", "sound": "Editing", "thumbnail": "Editing",
    "qa": "Reviewing", "qa_tech": "Reviewing", "legal": "Reviewing", "policy": "Reviewing",
    "review_meeting": "Learning", "learning": "Learning", "analytics": "Working", "tool_scout": "Researching",
}

ACTIONS_RE = re.compile(r"```actions\s*(\[.*?\])\s*```", re.S)

PROTOCOL = """
## How you work inside GTA Evolution (company protocol)
- You are one employee of an AI media company. Do the task below fully and honestly.
- Never invent facts, view counts or sources. If unsure, say so and mark confidence.
- Write the human-readable result first (markdown). Russian is the working language of the company.
- Then, if your work produces structured items, end with ONE fenced block exactly like:
```actions
[ {"type": "...", ...}, ... ]
```
Allowed action types (others are rejected by the permission gate):
- knowledge: {"type":"knowledge","kind":"research|format|mistake|insight|lesson|policy|tool","title":"","body":"","sources":["url"],"confidence":"high|medium|low"}
- idea: {"type":"idea","title":"","rubric":"","hook":"first 1-2 seconds","pitch":"","scores":{"viral":0-10,"relevance":0-10,"competition":0-10,"complexity":0-10,"monetization":0-10,"uniqueness":0-10}}  (competition/complexity: 10 = easy/low)
- select_ideas: {"type":"select_ideas","approve":[idea_id],"reject":[idea_id],"reason":""}
- script: {"type":"script","idea_id":0,"lang":"ru","content":{"title":"","duration_sec":0,"beats":[{"t":"0-2","voice":"","on_screen":"","visual":"what footage","sfx":""}],"twist":"","cta_question":""}}
- task: {"type":"task","title":"","agent_id":"","kind":"","input":"","priority":1-5}
- tool: {"type":"tool","name":"","url":"","kind":"","notes":""}
- experiment: {"type":"experiment","hypothesis":"","metric":"","variants":["A","B"]}
- prompt_change: {"type":"prompt_change","agent_id":"","new_content":"full new instructions","reason":""}
- approval: {"type":"approval","kind":"publish|spend|new_agent|account|tool_install|strategy","title":"","details":"","payload":{"video_id":0}}  (payload.video_id is REQUIRED for kind=publish)
- meeting: {"type":"meeting","kind":"review|strategy","title":"","participants":[],"notes":"markdown","decisions":[""]}
"""


def active_prompt(con, agent_id):
    r = con.execute("SELECT content, version FROM agent_prompts WHERE agent_id=? AND status='active' "
                    "ORDER BY version DESC LIMIT 1", (agent_id,)).fetchone()
    return (r["content"], r["version"]) if r else ("", 0)


def company_memory(con, limit=12):
    ks = db.rows(con, "SELECT kind,title,body FROM knowledge WHERE kind IN ('policy','lesson','format','mistake','insight') "
                      "ORDER BY id DESC LIMIT ?", (limit,))
    if not ks:
        return "(company memory is empty so far)"
    return "\n".join(f"- [{k['kind']}] {k['title']}: {k['body'][:400]}" for k in ks)


def upstream(con, task):
    ids = json.loads(task["depends_on"] or "[]")
    parts = []
    for i in ids:
        t = con.execute("SELECT id,title,agent_id,output FROM tasks WHERE id=?", (i,)).fetchone()
        if t and t["output"]:
            parts.append(f"### From task #{t['id']} ({t['agent_id']}): {t['title']}\n{t['output'][:6000]}")
    return "\n\n".join(parts)


def context_tables(con, task):
    """Give agents the live data they need (e.g. idea bank for the Creative Director)."""
    kind = task["kind"]
    out = []
    if kind in ("select", "script", "story", "strategy", "review_meeting"):
        ideas = db.rows(con, "SELECT id,title,rubric,hook,total,status FROM ideas WHERE project_id=? ORDER BY total DESC LIMIT 30",
                        (task["project_id"],))
        if ideas:
            out.append("## Idea bank (live)\n" + "\n".join(
                f"- #{i['id']} [{i['status']}] ({i['total']:.1f}) {i['title']} — {i['rubric']} | hook: {i['hook']}" for i in ideas))
    if kind in ("story", "legal", "policy", "qa", "package", "assets", "localize"):
        sc = db.rows(con, "SELECT s.id,s.idea_id,s.content FROM scripts s JOIN ideas i ON i.id=s.idea_id "
                          "WHERE i.project_id=? ORDER BY s.id DESC LIMIT 3", (task["project_id"],))
        for s in sc:
            out.append(f"## Script #{s['id']} for idea #{s['idea_id']}\n{s['content'][:5000]}")
    if kind in ("review_meeting", "analytics", "strategy"):
        m = db.rows(con, "SELECT platform,SUM(views) v,AVG(retention_pct) r FROM metrics GROUP BY platform")
        out.append("## Real platform metrics\n" + (json.dumps(m, ensure_ascii=False) if m else "No real metrics imported yet."))
        fails = db.rows(con, "SELECT id,title,agent_id,error FROM tasks WHERE status='failed' ORDER BY id DESC LIMIT 10")
        if fails:
            out.append("## Recent failures\n" + "\n".join(f"- #{f['id']} {f['agent_id']}: {f['title']} -> {str(f['error'])[:200]}" for f in fails))
    return "\n\n".join(out)


def build_prompt(con, task, agent):
    instructions, version = active_prompt(con, agent["id"])
    team = ", ".join(f"{r['id']} ({r['title']})" for r in db.rows(con, "SELECT id,title FROM agents WHERE implemented=1"))
    return f"""# You are {agent['name']} — {agent['title']} ({agent['dept']}) at GTA Evolution
Instructions version: v{version}

{instructions}

{PROTOCOL}
Valid agent_id values for action task (use exactly): {team}

## Company memory (lessons, policies, proven formats)
{company_memory(con)}

{context_tables(con, task)}

## Upstream results
{upstream(con, task) or '(none)'}

## YOUR TASK #{task['id']}: {task['title']}
{task['input'] or ''}
"""


def apply_actions(con, task, agent_id, text):
    m = ACTIONS_RE.search(text or "")
    if not m:
        return []
    try:
        actions = json.loads(m.group(1))
    except json.JSONDecodeError as e:
        db.log(con, "warning", f"Не удалось разобрать actions: {e}", agent_id, task["id"])
        return []
    applied = []
    for a in actions:
        ok, why = check_action(con, agent_id, a)
        if not ok:
            db.log(con, "blocked", f"Действие '{a.get('type')}' заблокировано: {why}", agent_id, task["id"])
            continue
        try:
            applied.append(_apply_one(con, task, agent_id, a))
        except Exception as e:  # never let one bad action kill the task
            db.log(con, "warning", f"Ошибка действия {a.get('type')}: {e}", agent_id, task["id"])
    return applied


def _apply_one(con, task, agent_id, a):
    t = a["type"]
    pid = task["project_id"]
    if t == "knowledge":
        kid = db.insert(con, "knowledge", kind=a.get("kind", "research"), title=a["title"], body=a.get("body", ""),
                        sources=a.get("sources", []), confidence=a.get("confidence"), agent_id=agent_id, task_id=task["id"])
        db.log(con, "knowledge", f"Добавил в базу знаний: {a['title']}", agent_id, task["id"])
        return ("knowledge", kid)
    if t == "idea":
        s = a.get("scores", {})
        weights = {"viral": 0.3, "relevance": 0.2, "uniqueness": 0.15, "monetization": 0.15, "competition": 0.1, "complexity": 0.1}
        total = sum(float(s.get(k, 0)) * w for k, w in weights.items())
        iid = db.insert(con, "ideas", project_id=pid, title=a["title"], rubric=a.get("rubric"), pitch=a.get("pitch"),
                        hook=a.get("hook"), scores=s, total=round(total, 2), agent_id=agent_id, task_id=task["id"])
        db.log(con, "idea", f"Новая идея #{iid}: {a['title']} (оценка {total:.1f})", agent_id, task["id"])
        return ("idea", iid)
    if t == "select_ideas":
        for i in a.get("approve", []):
            db.update(con, "ideas", int(i), status="approved")
        for i in a.get("reject", []):
            db.update(con, "ideas", int(i), status="rejected")
        db.log(con, "decision", f"Отбор идей: одобрены {a.get('approve')}, отклонены {a.get('reject')}. {a.get('reason','')}",
               agent_id, task["id"])
        return ("select", a.get("approve"))
    if t == "script":
        idea_id = int(a["idea_id"])
        ver = (con.execute("SELECT MAX(version) v FROM scripts WHERE idea_id=?", (idea_id,)).fetchone()["v"] or 0) + 1
        sid = db.insert(con, "scripts", idea_id=idea_id, version=ver, lang=a.get("lang", "ru"),
                        content=a["content"], agent_id=agent_id, task_id=task["id"])
        db.log(con, "script", f"Сценарий #{sid} v{ver} для идеи #{idea_id}", agent_id, task["id"])
        return ("script", sid)
    if t == "task":
        tid = db.insert(con, "tasks", project_id=pid, title=a["title"], agent_id=a["agent_id"], kind=a.get("kind", "plan"),
                        input=a.get("input", ""), priority=int(a.get("priority", 3)), depends_on=[task["id"]],
                        created_by=agent_id)
        db.log(con, "task_created", f"Поставил задачу #{tid} → {a['agent_id']}: {a['title']}", agent_id, task["id"])
        return ("task", tid)
    if t == "tool":
        con.execute("INSERT OR IGNORE INTO tools(name,url,kind,notes,found_by,created_at) VALUES(?,?,?,?,?,?)",
                    (a["name"], a.get("url"), a.get("kind"), a.get("notes"), agent_id, db.now()))
        con.commit()
        db.log(con, "tool", f"Нашёл инструмент: {a['name']}", agent_id, task["id"])
        return ("tool", a["name"])
    if t == "experiment":
        eid = db.insert(con, "experiments", hypothesis=a["hypothesis"], metric=a.get("metric"),
                        variants=a.get("variants", []), owner=agent_id)
        db.log(con, "experiment", f"Предложил эксперимент #{eid}: {a['hypothesis']}", agent_id, task["id"])
        return ("experiment", eid)
    if t == "prompt_change":
        target = a["agent_id"]
        ver = (con.execute("SELECT MAX(version) v FROM agent_prompts WHERE agent_id=?", (target,)).fetchone()["v"] or 0) + 1
        pid_ = db.insert(con, "agent_prompts", agent_id=target, version=ver, content=a["new_content"],
                         reason=a.get("reason"), author=agent_id, status="proposed")
        aid = db.insert(con, "approvals", kind="prompt_change", title=f"Новая инструкция v{ver} для {target}",
                        details=a.get("reason", ""), payload={"prompt_id": pid_}, requested_by=agent_id, task_id=task["id"])
        db.log(con, "approval", f"Запросил изменение инструкций {target} (заявка #{aid})", agent_id, task["id"])
        return ("prompt_change", pid_)
    if t == "approval":
        aid = db.insert(con, "approvals", kind=a.get("kind", "strategy"), title=a["title"], details=a.get("details", ""),
                        payload=a.get("payload"), requested_by=agent_id, task_id=task["id"])
        db.log(con, "approval", f"Запрос на одобрение #{aid}: {a['title']}", agent_id, task["id"])
        return ("approval", aid)
    if t == "meeting":
        mid = db.insert(con, "meetings", kind=a.get("kind", "review"), title=a["title"], participants=a.get("participants", []),
                        notes=a.get("notes", ""), decisions=a.get("decisions", []), task_id=task["id"])
        db.log(con, "meeting", f"Протокол встречи: {a['title']}", agent_id, task["id"])
        return ("meeting", mid)
    raise ValueError(f"unknown action {t}")


# ---------------------------------------------------------------- execution

def runnable(con, limit=10):
    if db.setting(con, "kill_switch") == "on":
        return []
    out = []
    for t in db.rows(con, "SELECT * FROM tasks WHERE status='queued' ORDER BY priority, id"):
        deps = json.loads(t["depends_on"] or "[]")
        if deps:
            st = [r["status"] for r in con.execute(f"SELECT status FROM tasks WHERE id IN ({','.join('?'*len(deps))})", deps)]
            if any(s in ("failed", "cancelled") for s in st):
                db.update(con, "tasks", t["id"], status="blocked", error="upstream task failed")
                db.log(con, "blocked", f"Задача #{t['id']} заблокирована: упала зависимость", t["agent_id"], t["id"])
                continue
            if len(st) != len(deps) or any(s != "done" for s in st):
                continue
        busy = con.execute("SELECT 1 FROM tasks WHERE agent_id=? AND status='running'", (t["agent_id"],)).fetchone()
        if busy or any(o["agent_id"] == t["agent_id"] for o in out):
            continue
        out.append(t)
        if len(out) >= limit:
            break
    return out


def execute(task_id, runtime_name=None):
    con = db.connect()
    task = dict(con.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone())
    agent = dict(con.execute("SELECT * FROM agents WHERE id=?", (task["agent_id"],)).fetchone())
    status = STATUS_BY_KIND.get(task["kind"], "Working")
    db.update(con, "tasks", task_id, status="running", started_at=db.now(), attempts=task["attempts"] + 1)
    con.execute("UPDATE agents SET status=?, current_task_id=? WHERE id=?", (status, task_id, agent["id"]))
    con.commit()
    db.log(con, "task_started", f"{agent['name']} начал: {task['title']}", agent["id"], task_id)
    try:
        if agent["runtime"] == "local":
            from factory import handlers
            ok, text, err = handlers.run(con, task)
            res_runtime, cost, tokens = "local", 0.0, 0
        else:
            rt = runtime_name or db.setting(con, "default_runtime", "claude_cli")
            toolset = "research" if task["kind"] in ("research", "trend_scan", "competitor", "tool_scout", "legal", "policy") else "writer"
            r = RUNTIMES[rt](build_prompt(con, task, agent), tier=agent["model_tier"] or "balanced", toolset=toolset)
            ok, text, err, res_runtime, cost, tokens = r.ok, r.text, r.error, r.runtime, r.cost_usd, r.tokens
        if ok:
            applied = apply_actions(con, task, agent["id"], text) if agent["runtime"] != "local" else []
            db.update(con, "tasks", task_id, status="done", output=text, finished_at=db.now(),
                      runtime_used=res_runtime, cost_usd=cost, tokens=tokens)
            db.log(con, "task_done", f"{agent['name']} завершил: {task['title']} ({len(applied)} действий)", agent["id"], task_id)
        elif "authenticate" in (err or "").lower() or "not found" in (err or "").lower():
            # runtime problem, not the agent's fault: requeue and raise the alarm instead of burning the queue
            db.update(con, "tasks", task_id, status="queued", error=f"runtime unavailable: {err[:300]}")
            db.set_setting(con, "kill_switch", "on")
            db.log(con, "system", f"Рантайм недоступен ({err[:120]}). Задача #{task_id} возвращена в очередь, "
                                  f"оркестратор остановлен. Нужно: `claude login`.", "technical-architect", task_id)
        else:
            db.update(con, "tasks", task_id, status="failed", error=err, finished_at=db.now(), runtime_used=res_runtime)
            db.log(con, "task_failed", f"{agent['name']} — ошибка: {err[:200]}", agent["id"], task_id)
        _add_spend(con, cost)
    except Exception as e:
        db.update(con, "tasks", task_id, status="failed", error=traceback.format_exc()[-2000:], finished_at=db.now())
        db.log(con, "task_failed", f"{agent['name']} — исключение: {e}", agent["id"], task_id)
    finally:
        con.execute("UPDATE agents SET status='Waiting', current_task_id=NULL WHERE id=?", (agent["id"],))
        con.commit()
        con.close()


def _add_spend(con, cost):
    if cost:
        cur = float(db.setting(con, "spent_this_month_usd", "0"))
        db.set_setting(con, "spent_this_month_usd", round(cur + cost, 4))


def run(loop=False, interval=10, max_parallel=None):
    con = db.init()
    max_parallel = max_parallel or int(db.setting(con, "max_parallel_llm", "3"))
    db.log(con, "system", f"Оркестратор запущен (parallel={max_parallel}, loop={loop})", "coo")
    with ThreadPoolExecutor(max_workers=max_parallel) as pool:
        while True:
            batch = runnable(con, max_parallel)
            if batch:
                list(pool.map(lambda t: execute(t["id"]), batch))
                continue
            if not loop:
                break
            time.sleep(interval)
    db.log(con, "system", "Оркестратор: очередь пуста, остановка", "coo")


if __name__ == "__main__":
    run(loop="--loop" in sys.argv)
