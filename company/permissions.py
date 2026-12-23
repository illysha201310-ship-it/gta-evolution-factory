"""Permission gate. Every agent action passes through here.

Rules (see docs/SECURITY_AND_PERMISSIONS.md):
- Publishing, spending, accounts, deleting, installing tools, new agents and
  prompt changes are NEVER executed by agents: they become approval requests
  that only the owner can approve in the dashboard or CLI.
- Some decisions are role-restricted (only Creative Director selects ideas, etc.).
"""

ROLE_RESTRICTED = {
    "select_ideas": {"creative-director", "ceo"},
    "prompt_change": {"ai-training-manager", "ceo"},
    "meeting": {"ceo", "coo", "cso", "head-of-analytics", "ai-training-manager", "head-of-research", "creative-director"},
}

# Actions that are always safe to record (they only write to the company DB).
FREE = {"knowledge", "idea", "script", "tool", "experiment", "approval", "task", "select_ideas", "prompt_change", "meeting"}

# Approval kinds an agent may request. The approval itself is decided by the owner.
LOCAL_KINDS = {"render", "qa_tech", "assets_scan"}

APPROVAL_KINDS ={"publish", "spend", "new_agent", "account", "tool_install", "strategy", "delete", "prompt_change"}


def check_action(con, agent_id, action):
    t = action.get("type")
    if t not in FREE:
        return False, f"неизвестный тип действия '{t}'"
    allowed = ROLE_RESTRICTED.get(t)
    if allowed and agent_id not in allowed:
        return False, f"только {sorted(allowed)} могут выполнять '{t}'"
    if t == "approval" and action.get("kind") not in APPROVAL_KINDS:
        return False, "недопустимый тип заявки"
    if t == "task":
        target = action.get("agent_id")
        row = con.execute("SELECT implemented, runtime FROM agents WHERE id=?", (target,)).fetchone()
        if row and row["runtime"] == "local" and action.get("kind") not in LOCAL_KINDS:
            return False, (f"'{target}' — локальный агент (код), он умеет только {sorted(LOCAL_KINDS)}; "
                           f"поставь задачу LLM-агенту (например production-manager)")
        if not row:
            return False, f"агент '{target}' не существует (новых агентов создаёт только владелец через заявку new_agent)"
        if not row["implemented"]:
            return False, f"агент '{target}' ещё не подключён"
        # anti-runaway: an agent may not spawn more than 8 tasks per hour
        n = con.execute("SELECT COUNT(*) c FROM tasks WHERE created_by=? AND created_at > strftime('%s','now')-3600",
                        (agent_id,)).fetchone()["c"]
        if n >= 8:
            return False, "лимит 8 новых задач в час на агента"
    return True, "ok"
