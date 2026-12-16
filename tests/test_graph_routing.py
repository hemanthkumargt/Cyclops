"""
Milestone 3: prove the LangGraph routing with FAKE agents (no LLM, no MCP).

We drive the compiled graph with stub nodes whose QA verdicts we script, and
assert the three control-flow outcomes the PRD cares about:
  - immediate pass
  - fail then pass (one retry)
  - unfixable: exactly max_attempts Dev attempts, then needs_review (AC #3)
"""

from codefix.graph import build_graph, initial_state, route_after_qa


def make_fake_nodes(qa_verdicts):
    """
    Build pm/dev/qa stub nodes. `qa_verdicts` is a list of booleans, one per
    Dev attempt, saying whether QA passes on that attempt. Records how often
    each node ran so tests can assert attempt counts.
    """
    calls = {"pm": 0, "dev": 0, "qa": 0}

    def pm(state):
        calls["pm"] += 1
        return {"diagnosis": "stub diagnosis", "check_script": "assert True"}

    def dev(state):
        calls["dev"] += 1
        n = state.get("attempts", 0) + 1
        return {"fixed_code": f"# attempt {n}", "attempts": n}

    def qa(state):
        calls["qa"] += 1
        idx = state["attempts"] - 1  # attempts is 1-based here
        passed = qa_verdicts[idx] if idx < len(qa_verdicts) else False
        qa_result = {
            "passed": passed,
            "stdout": "",
            "stderr": "" if passed else "AssertionError",
            "reason": "ok" if passed else "assertion failed",
            "timed_out": False,
        }
        update = {"qa_result": qa_result}
        if not passed:
            update["qa_feedback"] = f"attempt {state['attempts']} failed"
        return update

    return pm, dev, qa, calls


def run(qa_verdicts, max_attempts=3):
    pm, dev, qa, calls = make_fake_nodes(qa_verdicts)
    app = build_graph(pm, dev, qa)
    state = initial_state(
        original_code="x", error_message="e", expected_behavior=None,
        provider="fake", model="fake", max_attempts=max_attempts,
    )
    final = app.invoke(state)
    return final, calls


def test_immediate_pass():
    final, calls = run([True])
    assert final["status"] == "passed"
    assert calls == {"pm": 1, "dev": 1, "qa": 1}
    assert final["attempts"] == 1


def test_fail_then_pass_single_retry():
    final, calls = run([False, True])
    assert final["status"] == "passed"
    assert calls["dev"] == 2 and calls["qa"] == 2
    assert calls["pm"] == 1  # PM runs once, not per retry
    assert final["attempts"] == 2


def test_unfixable_stops_at_max_attempts():
    # Every attempt fails; must stop at exactly 3 Dev attempts, then escalate.
    final, calls = run([False, False, False, False, False])
    assert final["status"] == "needs_review"
    assert calls["dev"] == 3, "must not exceed max_attempts"
    assert calls["qa"] == 3
    assert final["attempts"] == 3


def test_custom_max_attempts():
    final, calls = run([False] * 10, max_attempts=2)
    assert final["status"] == "needs_review"
    assert calls["dev"] == 2


# --- route function in isolation -------------------------------------------

def test_route_pass():
    assert route_after_qa({"qa_result": {"passed": True}, "attempts": 1, "max_attempts": 3}) == "pass"


def test_route_retry():
    assert route_after_qa({"qa_result": {"passed": False}, "attempts": 1, "max_attempts": 3}) == "retry"


def test_route_give_up():
    assert route_after_qa({"qa_result": {"passed": False}, "attempts": 3, "max_attempts": 3}) == "give_up"
