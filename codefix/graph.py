"""
The Code-Fix LangGraph: START -> pm -> dev -> qa -> (conditional) -> dev | END.

Why a graph instead of a while-loop? The retry logic lives in one explicit
conditional edge with named outcomes, so the control flow is auditable (and
demoable in a viva) rather than buried in nested conditionals.

The three agent nodes are injected into `build_graph`. In Milestone 3 we pass
fakes to prove the routing; in Milestone 4 the same graph takes the real
PM/Dev/QA nodes. The routing never changes — only the node bodies do.

A node is a callable `(FixState) -> dict` returning a partial state update,
the standard LangGraph node contract.
"""

from __future__ import annotations

from typing import Callable

from langgraph.graph import END, START, StateGraph

from .state import FixState

Node = Callable[[FixState], dict]

DEFAULT_MAX_ATTEMPTS = 3


def route_after_qa(state: FixState) -> str:
    """
    The one conditional edge. Decides what happens after QA has run:

      - QA passed                         -> END (status set to "passed" by qa node)
      - QA failed, attempts < max         -> back to "dev" for another attempt
      - QA failed, attempts >= max         -> END (status "needs_review")

    `attempts` is incremented by the Dev node each time it writes code, so after
    the Nth dev->qa cycle attempts == N. With max_attempts == 3 this yields at
    most three Dev attempts and then escalation — never an unbounded loop.
    """
    qa_result = state.get("qa_result") or {}
    if qa_result.get("passed"):
        return "pass"

    attempts = state.get("attempts", 0)
    max_attempts = state.get("max_attempts", DEFAULT_MAX_ATTEMPTS)
    if attempts < max_attempts:
        return "retry"
    return "give_up"


def _finalize_passed(state: FixState) -> dict:
    return {"status": "passed"}


def _finalize_needs_review(state: FixState) -> dict:
    return {"status": "needs_review"}


def build_graph(pm_node: Node, dev_node: Node, qa_node: Node):
    """
    Wire the three agent nodes into the compiled state machine.

    We add two tiny terminal nodes (`passed`/`needs_review`) purely so the final
    status is written as part of the graph run regardless of which way QA went,
    keeping the status logic in the graph rather than in the caller.
    """
    graph = StateGraph(FixState)

    graph.add_node("pm", pm_node)
    graph.add_node("dev", dev_node)
    graph.add_node("qa", qa_node)
    graph.add_node("passed", _finalize_passed)
    graph.add_node("needs_review", _finalize_needs_review)

    graph.add_edge(START, "pm")
    graph.add_edge("pm", "dev")
    graph.add_edge("dev", "qa")

    graph.add_conditional_edges(
        "qa",
        route_after_qa,
        {
            "pass": "passed",
            "retry": "dev",
            "give_up": "needs_review",
        },
    )

    graph.add_edge("passed", END)
    graph.add_edge("needs_review", END)

    return graph.compile()


def initial_state(
    *,
    original_code: str,
    error_message: str,
    expected_behavior: str | None,
    provider: str,
    model: str,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
) -> FixState:
    """Build the starting state with all bookkeeping fields initialised."""
    return FixState(
        original_code=original_code,
        error_message=error_message,
        expected_behavior=expected_behavior,
        provider=provider,
        model=model,
        env_snapshot=None,
        diagnosis=None,
        check_script=None,
        fixed_code=None,
        qa_result=None,
        qa_feedback=None,
        missing_package=None,
        attempts=0,
        max_attempts=max_attempts,
        attempt_log=[],
        metrics={"tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0, "time_s": 0.0},
        status="running",
    )
