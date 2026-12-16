"""
The three agents, as async LangGraph nodes.

  PM  (LLM): root-cause diagnosis + a check_script QA will run. Does NOT fix.
  Dev (LLM): grounded in the real env via the toolkit, writes the fixed code.
  QA  (no LLM): runs fixed_code + check_script in the sandbox; the verdict is
       real execution, not an opinion.

Each node is built by a factory that captures the injected llm_call / toolkit,
so the graph wiring stays identical between fakes (tests) and real agents.

State-merge note: nodes read-modify-return `metrics` and `attempt_log` because
the graph runs strictly sequentially, so no concurrent-update reducer is needed
— keeping the accumulation explicit and easy to follow.
"""

from __future__ import annotations

import copy

from .llm import LLMCaller, extract_code, extract_json
from .pricing import estimate_cost_usd
from .state import FixState
from .toolkit import EnvToolkit

# ---------------------------------------------------------------------------
# prompts
# ---------------------------------------------------------------------------

PM_SYSTEM = """You are the PM agent in a code-repair pipeline. You are given a \
buggy Python snippet and the error it raises. Do TWO things and nothing else:

1. diagnosis: 2-5 sentences, plain English, explaining the ROOT CAUSE of the bug.
2. check_script: a short Python snippet that VERIFIES a fix. It will be appended \
AFTER the candidate fixed code in the SAME file and run as one script, so refer \
directly to the functions/classes/variables the code defines — do NOT re-import \
or redefine the user's code. Exercise the originally-failing case and use \
`assert` so the script exits non-zero if the behaviour is still wrong and exits \
zero (0) if it is correct. Keep it minimal and deterministic.

Do NOT write the fix yourself.

Respond with ONLY a JSON object: {"diagnosis": "...", "check_script": "..."}"""

DEV_SYSTEM = """You are the Dev agent in a code-repair pipeline. Rewrite the \
buggy Python code so it is correct, using the diagnosis provided.

Environment grounding (do not hallucinate dependencies):
- Python version: {python_version}
- Installed packages: {packages}
Use ONLY the standard library or packages in that list. If a correct fix truly \
requires a package that is NOT installed, do not import it; instead put a single \
line comment at the very top: `# MISSING_PACKAGE: <name>` and still return your \
best code.

Return ONLY the full corrected Python code. No explanation, no markdown fences \
unless you must — bare code is preferred."""

DEV_RETRY_SUFFIX = """

Your previous attempt FAILED verification. Previous code:
---
{previous_code}
---
QA feedback (fix this):
{qa_feedback}

Return the full corrected code again, addressing the feedback."""


# ---------------------------------------------------------------------------
# PM agent
# ---------------------------------------------------------------------------

def make_pm_node(llm_call: LLMCaller, toolkit: EnvToolkit | None = None,
                 check_timeout_s: float = 10.0):
    async def pm_node(state: FixState) -> dict:
        prompt = _pm_prompt(state)
        parsed, llm = await _ask_json(llm_call, prompt, required_keys=("diagnosis", "check_script"))

        diagnosis = (parsed or {}).get("diagnosis") or "No diagnosis produced."
        check_script = (parsed or {}).get("check_script") or ""

        # Risk mitigation (PRD section 11): the check_script must FAIL on the
        # original (still-buggy) code. If it doesn't, it can't tell a real fix
        # from a fake one, so regenerate once.
        tokens = llm.tokens_used
        if toolkit is not None and check_script:
            ok = await _check_script_fails_on_buggy_code(
                toolkit, state["original_code"], check_script, timeout_s=check_timeout_s)
            if not ok:
                parsed2, llm2 = await _ask_json(
                    llm_call,
                    prompt + "\n\nNOTE: your previous check_script did NOT fail on "
                             "the buggy code, so it cannot detect a real fix. Write a "
                             "stricter check that fails on the current broken code.",
                    required_keys=("diagnosis", "check_script"),
                )
                tokens += llm2.tokens_used
                if parsed2 and parsed2.get("check_script"):
                    diagnosis = parsed2.get("diagnosis") or diagnosis
                    check_script = parsed2["check_script"]

        return {
            "diagnosis": diagnosis,
            "check_script": check_script,
            "metrics": _add_tokens(state, tokens, llm, provider=state["provider"]),
        }

    return pm_node


def _pm_prompt(state: FixState) -> str:
    expected = state.get("expected_behavior") or "(not specified)"
    return (
        f"{PM_SYSTEM}\n\n"
        f"Buggy code:\n```python\n{state['original_code']}\n```\n\n"
        f"Error / traceback:\n{state['error_message']}\n\n"
        f"Expected behaviour: {expected}\n"
    )


# ---------------------------------------------------------------------------
# Dev agent
# ---------------------------------------------------------------------------

def make_dev_node(llm_call: LLMCaller, toolkit: EnvToolkit):
    async def dev_node(state: FixState) -> dict:
        # First action: ground in the real environment (cache in env_snapshot).
        env = state.get("env_snapshot")
        if env is None:
            pyver = await toolkit.get_python_version()
            pkgs = await toolkit.list_installed_packages()
            env = {
                "python_version": pyver.get("version", "unknown"),
                "packages": [p["name"] for p in pkgs],
            }

        prompt = _dev_prompt(state, env)
        llm = await llm_call(prompt)
        fixed_code = extract_code(llm.text)

        attempts = state.get("attempts", 0) + 1
        return {
            "env_snapshot": env,
            "fixed_code": fixed_code,
            "attempts": attempts,
            "metrics": _add_tokens(state, llm.tokens_used, llm, provider=state["provider"]),
        }

    return dev_node


def _dev_prompt(state: FixState, env: dict) -> str:
    pkgs = ", ".join(sorted(env["packages"]))
    base = DEV_SYSTEM.format(python_version=env["python_version"], packages=pkgs)
    body = (
        f"\n\nDiagnosis from PM:\n{state.get('diagnosis')}\n\n"
        f"Buggy code:\n```python\n{state['original_code']}\n```\n"
    )
    prompt = base + body
    if state.get("qa_feedback") and state.get("fixed_code"):
        prompt += DEV_RETRY_SUFFIX.format(
            previous_code=state["fixed_code"],
            qa_feedback=state["qa_feedback"],
        )
    return prompt


# ---------------------------------------------------------------------------
# QA agent (no LLM)
# ---------------------------------------------------------------------------

def make_qa_node(toolkit: EnvToolkit, timeout_s: float = 10.0):
    async def qa_node(state: FixState) -> dict:
        script = (state.get("fixed_code") or "") + "\n\n" + (state.get("check_script") or "")
        exec_result = await toolkit.execute_code(script, timeout_s=timeout_s)

        passed = (exec_result["exit_code"] == 0) and not exec_result["timed_out"]
        qa_result = {
            "passed": passed,
            "stdout": exec_result["stdout"],
            "stderr": exec_result["stderr"],
            "timed_out": exec_result["timed_out"],
            "reason": _verdict_reason(exec_result, passed),
        }

        update: dict = {"qa_result": qa_result}
        missing = _detect_missing_package(exec_result["stderr"])
        if not passed:
            update["qa_feedback"] = _build_feedback(exec_result, missing)
            if missing:
                update["missing_package"] = missing

        # Append to attempt_log (read-modify-return; sequential graph).
        log = copy.deepcopy(state.get("attempt_log", []))
        log.append({
            "attempt": state.get("attempts", len(log) + 1),
            "fixed_code": state.get("fixed_code", ""),
            "qa_result": qa_result,
            "tokens_in": state.get("metrics", {}).get("tokens_in", 0),
            "tokens_out": state.get("metrics", {}).get("tokens_out", 0),
        })
        update["attempt_log"] = log
        return update

    return qa_node


# ---------------------------------------------------------------------------
# QA helpers (deterministic feedback)
# ---------------------------------------------------------------------------

def _verdict_reason(r: dict, passed: bool) -> str:
    if passed:
        return "Fix verified: check script passed (exit 0)."
    if r["timed_out"]:
        return "Execution timed out — likely an infinite loop or hang."
    tail = _last_lines(r["stderr"], 1)
    return f"Check failed (exit {r['exit_code']}): {tail}" if tail else f"Check failed (exit {r['exit_code']})."


def _build_feedback(r: dict, missing: str | None) -> str:
    """Deterministic, structured feedback for the next Dev attempt."""
    if missing:
        return (
            f"ModuleNotFoundError: the package '{missing}' is NOT installed in this "
            f"environment. Do not use it. Rewrite the fix using only the standard "
            f"library or already-installed packages."
        )
    if r["timed_out"]:
        return ("The code timed out (likely an infinite loop). Ensure the logic "
                "terminates — check loop conditions and recursion base cases.")
    tail = _last_lines(r["stderr"], 15)
    return f"The fix did not pass verification. Last output:\n{tail}"


def _detect_missing_package(stderr: str) -> str | None:
    import re
    m = re.search(r"ModuleNotFoundError: No module named ['\"]([\w\.]+)['\"]", stderr)
    if m:
        return m.group(1).split(".")[0]
    return None


def _last_lines(text: str, n: int) -> str:
    lines = (text or "").rstrip().splitlines()
    return "\n".join(lines[-n:]) if lines else ""


# ---------------------------------------------------------------------------
# structured-output + metrics helpers
# ---------------------------------------------------------------------------

async def _ask_json(llm_call: LLMCaller, prompt: str, required_keys):
    """
    Call the LLM and parse a JSON object. One automatic re-ask on malformed
    output (PRD section 11). Returns (parsed_or_None, last_LLMResult). The
    second call's tokens are the caller's responsibility to add if it re-asks.
    """
    llm = await llm_call(prompt)
    parsed = extract_json(llm.text)
    if parsed and all(k in parsed for k in required_keys):
        return parsed, llm
    # Re-ask once, more forcefully.
    llm2 = await llm_call(
        prompt + "\n\nIMPORTANT: respond with ONLY valid JSON containing exactly "
                 f"these keys: {list(required_keys)}. No prose, no code fences."
    )
    parsed2 = extract_json(llm2.text)
    # Report combined tokens via a synthetic result so callers add them once.
    llm2.tokens_used = llm.tokens_used + llm2.tokens_used
    llm2.tokens_in = llm.tokens_in + llm2.tokens_in
    llm2.tokens_out = llm.tokens_out + llm2.tokens_out
    return (parsed2 if parsed2 else parsed), llm2


async def _check_script_fails_on_buggy_code(toolkit: EnvToolkit, original_code: str,
                                            check_script: str, timeout_s: float = 10.0) -> bool:
    """True iff the check correctly FAILS when run against the buggy original."""
    script = original_code + "\n\n" + check_script
    result = await toolkit.execute_code(script, timeout_s=timeout_s)
    # A good check should NOT pass on the broken code (non-zero or timeout).
    return (result["exit_code"] != 0) or result["timed_out"]


def _add_tokens(state: FixState, tokens_total: int, llm, provider: str) -> dict:
    """Accumulate token/cost metrics onto the running metrics dict."""
    metrics = copy.deepcopy(state.get("metrics", {
        "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0, "time_s": 0.0,
    }))
    metrics["tokens_in"] = metrics.get("tokens_in", 0) + llm.tokens_in
    metrics["tokens_out"] = metrics.get("tokens_out", 0) + llm.tokens_out
    metrics["tokens_total"] = metrics.get("tokens_total", 0) + tokens_total
    metrics["cost_usd"] = round(
        metrics.get("cost_usd", 0.0) + estimate_cost_usd(provider, tokens_total), 6
    )
    return metrics
