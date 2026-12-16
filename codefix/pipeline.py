"""
Pipeline orchestration: build the real graph (PM/Dev/QA) over the Cyclops
router + an EnvToolkit, run it, and finalize run-level metrics.

`run_fix(...)` is the single entry point the FastAPI endpoint calls.
"""

from __future__ import annotations

import time
from typing import Callable, Optional

from .agents import make_dev_node, make_pm_node, make_qa_node
from .graph import build_graph, initial_state
from .llm import make_llm_caller
from .state import FixState
from .toolkit import EnvToolkit, InProcessToolkit, MCPToolkit


def _finalize_metrics(state: FixState, elapsed_s: float) -> dict:
    metrics = dict(state.get("metrics", {}))
    metrics["time_s"] = round(elapsed_s, 3)
    metrics["attempts"] = state.get("attempts", 0)
    # Reuse the existing Cyclops CO2 estimator so the stat matches quick-answer
    # mode's format (PRD acceptance criterion 5).
    try:
        from usage_tracker import UsageTracker  # when run from providers/ on path
    except ImportError:
        from providers.usage_tracker import UsageTracker
    total = metrics.get("tokens_total", metrics.get("tokens_in", 0) + metrics.get("tokens_out", 0))
    metrics["estimated_co2_grams"] = UsageTracker().estimate_co2(total)
    return metrics


async def run_fix(
    *,
    router,
    original_code: str,
    error_message: str,
    provider: str,
    model: str,
    api_key: Optional[str] = None,
    expected_behavior: Optional[str] = None,
    max_attempts: int = 3,
    qa_timeout_s: float = 10.0,
    toolkit: Optional[EnvToolkit] = None,
    use_mcp: bool = True,
    on_event: Optional[Callable[[dict], None]] = None,
) -> FixState:
    """
    Run the full Code-Fix pipeline and return the final FixState.

    If `toolkit` is given it is used as-is (tests inject a fake). Otherwise we
    try the MCP server over stdio and fall back to in-process on failure
    (PRD section 11 mitigation).

    `on_event(evt)` is called with a small dict before each agent runs, so the
    endpoint can surface live progress ("Diagnosing" / "Writing fix" /
    "Verifying") to the widget via polling.
    """
    def emit(stage: str, state: FixState) -> None:
        if on_event:
            on_event({"stage": stage, "attempt": state.get("attempts", 0)})

    def traced(stage: str, node):
        async def inner(s: FixState) -> dict:
            emit(stage, s)
            return await node(s)
        return inner
    llm_call = make_llm_caller(router, provider=provider, model=model, api_key=api_key)
    state = initial_state(
        original_code=original_code,
        error_message=error_message,
        expected_behavior=expected_behavior,
        provider=provider,
        model=model,
        max_attempts=max_attempts,
    )

    start = time.time()

    async def _run_with(tk: EnvToolkit) -> FixState:
        app = build_graph(
            traced("diagnosing", make_pm_node(llm_call, toolkit=tk, check_timeout_s=qa_timeout_s)),
            traced("writing_fix", make_dev_node(llm_call, tk)),
            traced("verifying", make_qa_node(tk, timeout_s=qa_timeout_s)),
        )
        result = await app.ainvoke(state)
        emit("done", result)
        return result

    if toolkit is not None:
        final = await _run_with(toolkit)
    elif use_mcp:
        try:
            async with MCPToolkit() as tk:
                final = await _run_with(tk)
        except Exception:
            # MCP transport problem -> documented fallback to in-process tools.
            final = await _run_with(InProcessToolkit())
    else:
        final = await _run_with(InProcessToolkit())

    final["metrics"] = _finalize_metrics(final, time.time() - start)
    return final
