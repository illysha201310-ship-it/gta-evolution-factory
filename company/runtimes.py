"""Pluggable model runtimes. Swap models/providers without touching agents.

Every runtime takes a full prompt text and returns RunResult. Agents never
call a provider directly — the orchestrator picks the runtime from settings
and agent tier, so replacing Claude with another model is a config change.
"""
import json
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKSPACE = ROOT / "workspace"

TIER_MODELS = {
    "claude_cli": {"fast": "haiku", "balanced": "sonnet", "deep": "opus"},
}

# Tools an LLM agent may use inside its own run. Nothing that can publish,
# spend money or delete outside the workspace.
SAFE_TOOLS = {
    "research": "WebSearch,WebFetch,Read,Glob,Grep",
    "writer": "Read,Glob,Grep",
    "builder": "Read,Glob,Grep,Write,Edit",
}


@dataclass
class RunResult:
    ok: bool
    text: str = ""
    error: str = ""
    cost_usd: float = 0.0
    tokens: int = 0
    runtime: str = ""
    raw: dict = field(default_factory=dict)


def _clean_env():
    """Strip variables inherited from a parent Claude session so the child CLI
    uses its own login (otherwise it tries to piggyback on the host session)."""
    env = dict(os.environ)
    for k in list(env):
        if k.startswith(("CLAUDE_CODE_", "CLAUDECODE", "ANTHROPIC_BASE_URL", "CLAUDE_AGENT_SDK", "CLAUDE_PID",
                         "CLAUDE_EFFORT", "CLAUDE_PREVIEW")) or k in ("AI_AGENT", "BAGGAGE"):
            env.pop(k, None)
    return env


def find_claude():
    p = shutil.which("claude")
    if p:
        return p
    cand = Path.home() / ".local" / "bin" / ("claude.exe" if os.name == "nt" else "claude")
    return str(cand) if cand.exists() else None


def run_claude_cli(prompt, tier="balanced", toolset="writer", timeout=900):
    exe = find_claude()
    if not exe:
        return RunResult(False, error="claude CLI not found", runtime="claude_cli")
    WORKSPACE.mkdir(exist_ok=True)
    model = TIER_MODELS["claude_cli"].get(tier, "sonnet")
    cmd = [exe, "-p", "--model", model, "--output-format", "json",
           "--allowedTools", SAFE_TOOLS.get(toolset, SAFE_TOOLS["writer"]),
           "--permission-mode", "default"]
    try:
        p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8",
                           timeout=timeout, cwd=WORKSPACE, env=_clean_env())
    except subprocess.TimeoutExpired:
        return RunResult(False, error=f"timeout after {timeout}s", runtime=f"claude_cli:{model}")
    try:
        data = json.loads(p.stdout.strip().splitlines()[-1]) if p.stdout.strip() else {}
    except (json.JSONDecodeError, IndexError):
        return RunResult(False, error=(p.stderr or p.stdout)[-2000:], runtime=f"claude_cli:{model}")
    usage = data.get("usage") or {}
    tokens = sum(int(usage.get(k) or 0) for k in ("input_tokens", "output_tokens",
                                                   "cache_read_input_tokens", "cache_creation_input_tokens"))
    if data.get("is_error"):
        return RunResult(False, error=str(data.get("result"))[:2000], runtime=f"claude_cli:{model}", raw=data)
    return RunResult(True, text=data.get("result", ""), cost_usd=float(data.get("total_cost_usd") or 0),
                     tokens=tokens, runtime=f"claude_cli:{model}", raw=data)


def run_codex_cli(prompt, tier="balanced", toolset="writer", timeout=900):
    exe = shutil.which("codex")
    if not exe:
        return RunResult(False, error="codex CLI not found", runtime="codex_cli")
    p = subprocess.run([exe, "exec", "--skip-git-repo-check", "-"], input=prompt, capture_output=True,
                       text=True, encoding="utf-8", timeout=timeout, cwd=WORKSPACE)
    return RunResult(p.returncode == 0, text=p.stdout, error=p.stderr[-2000:], runtime="codex_cli")


def run_gemini_cli(prompt, tier="balanced", toolset="writer", timeout=900):
    exe = shutil.which("gemini")
    if not exe:
        return RunResult(False, error="gemini CLI not found", runtime="gemini_cli")
    p = subprocess.run([exe, "--skip-trust", "-p", "Follow the instructions given on stdin."], input=prompt, capture_output=True,
                       text=True, encoding="utf-8", timeout=timeout, cwd=WORKSPACE)
    return RunResult(p.returncode == 0, text=p.stdout, error=p.stderr[-2000:], runtime="gemini_cli")


def run_cheap(prompt, timeout=240):
    """черновая работа без токенов Claude: Gemini CLI (бесплатно), не ответил → Claude fast. Личные данные сюда не давать"""
    try:
        r = run_gemini_cli(prompt, timeout=timeout)
        if r.ok and r.text.strip():
            return r
    except Exception:  # noqa: BLE001
        pass
    return run_claude_cli(prompt, tier="fast", timeout=timeout)


RUNTIMES = {
    "claude_cli": run_claude_cli,
    "codex_cli": run_codex_cli,
    "gemini_cli": run_gemini_cli,
}


def health():
    """Real check of each runtime with a tiny prompt. Used by audit + dashboard."""
    out = {}
    r = run_claude_cli("Reply with exactly: OK", tier="fast", timeout=120)
    out["claude_cli"] = {"ok": r.ok and "OK" in r.text, "error": r.error[:300]}
    for name in ("codex_cli", "gemini_cli"):
        exe = shutil.which(name.split("_")[0])
        out[name] = {"ok": None, "error": "installed, auth not verified" if exe else "not installed"}
    return out
