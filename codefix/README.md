# Cyclops — Code-Fix Mode

A second mode for Cyclops that doesn't just *suggest* a fix for buggy Python —
it **writes a fix and actually runs it** before showing it to you. Instead of a
single LLM call, a request goes through a **3-agent LangGraph pipeline** where
the fix is verified by real execution in a sandbox, grounded in your real
environment via an MCP server, with a bounded retry loop.

This feature is additive: it lives entirely in [`codefix/`](.) and is mounted
next to the existing quick-answer routes. Nothing in the original
`/query` flow, router, or extension behaviour was changed.

---

## Why 3 agents instead of one call?

| Agent | Role | LLM? |
|---|---|---|
| **PM** | Reads the code + error, writes a plain-English root-cause **diagnosis** and a **check script** (a pass/fail driver for the fix). | Yes |
| **Dev** | Checks the **real environment** (Python version, installed packages) via MCP, then writes the fixed code from the diagnosis — and, on retries, from QA's feedback. | Yes |
| **QA** | **Runs** `fixed_code + check_script` in the sandbox and reports pass/fail with specifics. The verdict is execution, not opinion. | **No** |

The point: an LLM judging its own fix is exactly the failure mode we want to
avoid. QA is independent of whoever wrote the fix, and its verdict is ground
truth — the code either runs and passes the check, or it doesn't.

---

## Architecture

```
Chrome extension (content.js)  — mode toggle: Quick Answer | Code-Fix
        │  POST /code-fix  {code, error, language, expected?, provider, model}
        ▼
FastAPI backend (main.py)  ──►  codefix/api.py router  ──►  background run
        │
        ▼
LangGraph pipeline (codefix/graph.py)
   ┌──────────┐     ┌──────────┐     ┌──────────┐
   │ PM (LLM) │ ──► │ Dev (LLM)│ ──► │ QA (exec)│
   └──────────┘     └────▲─────┘     └────┬─────┘
                         │  fail & attempts < max_attempts (3)
                         └────────────────┤
                                          │ pass, or attempts >= max
                                          ▼
                                     passed | needs_review
   Dev & QA ── EnvToolkit ──►  cyclops-env MCP server (stdio)
                               [get_python_version, list_installed_packages,
                                check_package_available, execute_code]

LLM calls go through the EXISTING Cyclops ModelRouter (providers/router.py).
```

### Files

| File | Responsibility |
|---|---|
| `codefix/state.py` | `FixState` — the shared graph state ("notebook") |
| `codefix/graph.py` | The state machine + the one conditional retry edge |
| `codefix/agents.py` | PM / Dev / QA nodes (injected llm_call + toolkit) |
| `codefix/llm.py` | Adapter over the existing ModelRouter + JSON/code parsing |
| `codefix/toolkit.py` | `MCPToolkit` (stdio) and `InProcessToolkit` fallback |
| `codefix/mcp_server.py` | The `cyclops-env` MCP server (thin wrapper) |
| `codefix/env_tools.py` | The 4 tools as plain functions |
| `codefix/sandbox.py` | Untrusted-code execution (subprocess, timeout, limits) |
| `codefix/pricing.py` | Illustrative price table for the cost metric |
| `codefix/api.py` | `/code-fix` endpoints (POST + polling) |
| `codefix/pipeline.py` | Wires everything together; `run_fix(...)` |
| `codefix/demo/` | Demo bug set + baseline-vs-pipeline evaluation |

---

## Setup

The agentic stack (langgraph, mcp, adapters) has **no Python 3.14 wheels yet**,
so use **Python 3.11–3.13**:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-codefix.txt
```

> This bumps `pydantic` to ≥2.11 and pins `starlette<0.39` (both required for
> `mcp` + `fastapi 0.115` to coexist). Noted in `requirements.txt`.

## Run

```bash
uvicorn main:app --reload --port 8001          # backend (serves /query AND /code-fix)
```

Then load `extension/` as an unpacked Chrome extension (see the main README),
select some buggy code, switch the toolbar to **Code-Fix**, paste the error,
and click **Fix**.

Local model (no API key): `ollama serve` and pick **Ollama (local)** in the
provider dropdown. For Gemini/OpenAI/Claude, onboard a key via `/onboard` first
(same as quick-answer mode).

---

## API

`POST /code-fix` (header `X-Session-Id`) starts a run and returns `202` with a
`run_id`. The run executes in the background; poll these to follow it:

- `GET /code-fix/{run_id}` → `{status, result, error}` (`result` is set once
  `status` is `passed` / `needs_review`).
- `GET /code-fix/{run_id}/events` → the stage timeline
  (`queued → diagnosing → writing_fix → verifying → done`).

We chose **polling over SSE** because the existing backend is plain
request/response — polling needs no streaming infrastructure and is the simpler
fit. `result` matches PRD §6.6:

```json
{
  "status": "passed | needs_review",
  "fixed_code": "...", "diagnosis": "...",
  "qa": {"passed": true, "reason": "..."},
  "attempts": 2,
  "attempt_log": [ ... ],
  "metrics": {"tokens_in": 0, "tokens_out": 0, "tokens_total": 0,
              "cost_usd": 0.0, "time_s": 0.0, "attempts": 2,
              "estimated_co2_grams": 0.0}
}
```

---

## Safety / sandbox (v1 bar)

`execute_code` runs LLM-generated code, so it is treated as untrusted
(`codefix/sandbox.py`):

- separate **subprocess** in a fresh temp dir, deleted afterwards;
- hard **wall-clock timeout** (default 10s) with a **process-group kill**, so
  loops *and* spawned children die;
- output **capped** at 20 KB per stream;
- CPU-time and address-space **rlimits** where the OS honours them;
- **minimal environment** — the child gets `PATH` and little else, and
  explicitly **no API keys**;
- the interpreter runs with `-I` (isolated mode).

**Honest limitation:** this is *process-level* isolation, not a container. A
determined escape is possible. Stronger isolation (Docker, `--network none`,
seccomp) is future work. The course demo runs backend + MCP server locally.

**Known MCP limitation:** the MCP server reports the environment of the machine
it runs on. If the backend isn't on the user's machine, "installed packages"
means the *backend's* environment. For the demo, run backend + MCP locally.

---

## Testing

```bash
pytest -q
```

- `tests/test_env_tools.py` — the 4 MCP tools + sandbox (timeout, output cap,
  no-key leakage, isolation).
- `tests/test_graph_routing.py` — routing with fake agents (pass / retry /
  needs_review-at-exactly-3).
- `tests/test_agents_pipeline.py` — real agents + real sandbox over the four
  acceptance scenarios.
- `tests/test_pipeline_mcp.py` — the pipeline over the **real** stdio MCP server.
- `tests/test_api.py` — the HTTP endpoints end to end.

Standalone MCP check (spawns the server over stdio and calls each tool):

```bash
python -m codefix.scripts.mcp_smoke_client
```

## Evaluation (baseline vs pipeline)

```bash
# real provider:
python -m codefix.demo.evaluate --provider ollama --model llama3
CYCLOPS_API_KEY=... python -m codefix.demo.evaluate --provider gemini --model gemini-2.0-flash
# offline harness check (scripted oracle, not a real LLM):
python -m codefix.demo.evaluate --stub
```

Writes a Markdown table (`codefix/demo/results.md`) comparing the single-call
baseline against the pipeline per snippet: attempts, tokens, cost, time,
pass/fail. The scoring is independent (each candidate fix is run against the
snippet's canonical check), so the comparison is apples-to-apples.

---

## Viva cheat-sheet

- **Why 3 agents, not one?** Separation of roles — diagnose, fix, verify. QA is
  independent of the author of the fix.
- **Why isn't QA an LLM?** An LLM judging its own fix is the failure mode we're
  avoiding; execution is ground truth.
- **Why MCP?** To ground the Dev agent in the *real* environment (packages,
  version) so it doesn't hallucinate dependencies, and to keep execution behind
  one clean tool interface.
- **Why LangGraph?** Explicit shared state and a single conditional retry edge —
  the control flow is auditable, not buried in nested while-loops.
- **How do you stop infinite loops / cost blowups?** `max_attempts=3`, a
  per-run execution timeout, then escalation to `needs_review`.
- **How is this different from a general coding agent?** Narrow, transparent,
  role-separated pipeline embedded in our own tool, with bounded retries and
  per-fix metrics — not an open-ended autonomous agent.
- **What's the MCP fallback?** If the stdio server can't start, the pipeline
  falls back to calling the same functions in-process (`InProcessToolkit`), so
  the feature still works.
