"""GTA Evolution — company database (SQLite, stdlib only).

Single source of truth for agents, tasks, events, content, metrics, finance,
knowledge, approvals. The dashboard only ever reads from here, so nothing is
shown that did not actually happen.
"""
import json
import sqlite3
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DB_PATH = DATA / "company.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE IF NOT EXISTS agents (
  id TEXT PRIMARY KEY,            -- slug, e.g. 'trend-hunter'
  name TEXT, title TEXT, dept TEXT, reports_to TEXT,
  runtime TEXT,                   -- llm | local | hybrid
  model_tier TEXT,                -- fast | balanced | deep
  status TEXT DEFAULT 'Waiting',  -- Working Researching Planning Writing Editing Reviewing Learning Waiting Completed Failed
  current_task_id INTEGER,
  implemented INTEGER DEFAULT 1,  -- 0 = defined but not yet wired (shown honestly)
  tools TEXT, kpis TEXT,
  created_at REAL
);

CREATE TABLE IF NOT EXISTS agent_prompts (     -- versioned instructions, rollback-able
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  agent_id TEXT, version INTEGER, content TEXT,
  reason TEXT, author TEXT, status TEXT DEFAULT 'active',  -- proposed | active | archived | rejected
  created_at REAL
);

CREATE TABLE IF NOT EXISTS projects (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT, kind TEXT, status TEXT DEFAULT 'active', brief TEXT, created_at REAL
);

CREATE TABLE IF NOT EXISTS tasks (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id INTEGER, title TEXT, kind TEXT, agent_id TEXT,
  status TEXT DEFAULT 'queued',   -- queued running done failed blocked waiting_approval cancelled
  priority INTEGER DEFAULT 3,     -- 1 highest
  depends_on TEXT DEFAULT '[]',   -- json list of task ids
  input TEXT, output TEXT, error TEXT,
  runtime_used TEXT, cost_usd REAL DEFAULT 0, tokens INTEGER DEFAULT 0,
  attempts INTEGER DEFAULT 0, quality REAL,
  created_by TEXT, created_at REAL, started_at REAL, finished_at REAL, due_at REAL
);

CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL, agent_id TEXT, task_id INTEGER, kind TEXT, message TEXT, data TEXT
);

CREATE TABLE IF NOT EXISTS ideas (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id INTEGER, title TEXT, rubric TEXT, pitch TEXT, hook TEXT,
  scores TEXT, total REAL, status TEXT DEFAULT 'new',   -- new shortlisted approved rejected produced
  agent_id TEXT, task_id INTEGER, created_at REAL
);

CREATE TABLE IF NOT EXISTS scripts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  idea_id INTEGER, version INTEGER, lang TEXT, content TEXT,
  status TEXT DEFAULT 'draft', agent_id TEXT, task_id INTEGER, created_at REAL
);

CREATE TABLE IF NOT EXISTS videos (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  idea_id INTEGER, script_id INTEGER, title TEXT, lang TEXT,
  stage TEXT DEFAULT 'idea',      -- idea script assets production qa ready published rejected
  file_path TEXT, duration REAL, edl TEXT, qa TEXT, packages TEXT, published TEXT,
  is_test INTEGER DEFAULT 0, created_at REAL, updated_at REAL
);

CREATE TABLE IF NOT EXISTS metrics (            -- ONLY imported real platform data
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  video_id INTEGER, platform TEXT, date TEXT,
  views INTEGER, avg_view_sec REAL, retention_pct REAL, completion_pct REAL,
  subs_gained INTEGER, likes INTEGER, comments INTEGER, shares INTEGER,
  revenue_eur REAL, source TEXT, created_at REAL
);

CREATE TABLE IF NOT EXISTS finance (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  date TEXT, kind TEXT, category TEXT, amount_eur REAL, note TEXT, source TEXT, created_at REAL
);

CREATE TABLE IF NOT EXISTS knowledge (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT,                      -- research instruction format mistake insight lesson policy tool
  title TEXT, body TEXT, tags TEXT, agent_id TEXT, task_id INTEGER,
  confidence TEXT, sources TEXT, created_at REAL
);

CREATE TABLE IF NOT EXISTS approvals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT,                      -- publish spend new_agent prompt_change account delete tool_install strategy
  title TEXT, details TEXT, payload TEXT, requested_by TEXT, task_id INTEGER,
  status TEXT DEFAULT 'pending',  -- pending approved rejected
  decision_note TEXT, created_at REAL, decided_at REAL
);

CREATE TABLE IF NOT EXISTS meetings (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT, title TEXT, participants TEXT, notes TEXT, decisions TEXT, task_id INTEGER, created_at REAL
);

CREATE TABLE IF NOT EXISTS experiments (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  hypothesis TEXT, metric TEXT, variants TEXT, status TEXT DEFAULT 'proposed', result TEXT,
  owner TEXT, created_at REAL
);

CREATE TABLE IF NOT EXISTS tools (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT UNIQUE, url TEXT, kind TEXT,
  status TEXT DEFAULT 'candidate', -- candidate evaluating approved installed rejected
  notes TEXT, found_by TEXT, created_at REAL
);

CREATE TABLE IF NOT EXISTS clips (               -- live-stream moments cut by the clipper
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  channel TEXT, streamer TEXT, category TEXT, stream_title TEXT,
  burst_ts REAL, clip_start REAL, clip_end REAL,
  score REAL, rate REAL, baseline REAL, hype REAL, n_msgs INTEGER, n_users INTEGER,
  top_msgs TEXT, transcript TEXT, title TEXT,
  file_path TEXT, cover_path TEXT, duration REAL,
  status TEXT DEFAULT 'rendering',  -- rendering pending approved rejected failed published
  error TEXT, export_dir TEXT, task_id INTEGER, created_at REAL, decided_at REAL
);

CREATE TABLE IF NOT EXISTS chat_stats (            -- per-minute chat activity, real counts only
  channel TEXT, minute REAL, msgs INTEGER, peak_score REAL, live INTEGER,
  PRIMARY KEY (channel, minute)
);

CREATE INDEX IF NOT EXISTS ix_tasks_status ON tasks(status);
CREATE INDEX IF NOT EXISTS ix_events_ts ON events(ts);
"""

DEFAULT_SETTINGS = {
    "company_name": "GTA Evolution",
    "monthly_budget_usd": "0",          # paid API spend allowed without approval
    "spent_this_month_usd": "0",
    "autonomy_level": "supervised",     # supervised | semi | full (publishing ALWAYS needs approval)
    "default_runtime": "claude_cli",
    "max_parallel_llm": "3",
    "kill_switch": "off",
}


def connect():
    DATA.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    return con


def init():
    con = connect()
    con.executescript(SCHEMA)
    for k, v in DEFAULT_SETTINGS.items():
        con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, v))
    if "lang" not in [r[1] for r in con.execute("PRAGMA table_info(clips)")]:
        con.execute("ALTER TABLE clips ADD COLUMN lang TEXT DEFAULT 'ru'")
    if "source_id" not in [r[1] for r in con.execute("PRAGMA table_info(clips)")]:
        con.execute("ALTER TABLE clips ADD COLUMN source_id TEXT")
    if "emotion" not in [r[1] for r in con.execute("PRAGMA table_info(clips)")]:
        con.execute("ALTER TABLE clips ADD COLUMN emotion REAL")
    con.commit()
    return con


def now():
    return time.time()


def setting(con, key, default=None):
    r = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r["value"] if r else default


def set_setting(con, key, value):
    con.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, str(value)))
    con.commit()


def log(con, kind, message, agent_id=None, task_id=None, data=None):
    con.execute("INSERT INTO events(ts,agent_id,task_id,kind,message,data) VALUES(?,?,?,?,?,?)",
                (now(), agent_id, task_id, kind, message, json.dumps(data, ensure_ascii=False) if data else None))
    con.commit()


def rows(con, sql, args=()):
    return [dict(r) for r in con.execute(sql, args).fetchall()]


def insert(con, table, **fields):
    fields.setdefault("created_at", now())
    cols = ",".join(fields)
    q = ",".join("?" for _ in fields)
    cur = con.execute(f"INSERT INTO {table}({cols}) VALUES({q})",
                      [json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for v in fields.values()])
    con.commit()
    return cur.lastrowid


def update(con, table, row_id, **fields):
    sets = ",".join(f"{k}=?" for k in fields)
    con.execute(f"UPDATE {table} SET {sets} WHERE id=?",
                [json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for v in fields.values()] + [row_id])
    con.commit()
