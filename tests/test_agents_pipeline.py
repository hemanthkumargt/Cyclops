"""
Milestone 4: the REAL agents (PM/Dev/QA) running the full pipeline, with a
scripted fake LLM but the REAL sandbox (InProcessToolkit). QA genuinely
executes the code — that is the feature under test.

Covers acceptance criteria 1-4:
  1. simple bug fixed, status=passed
  2. missing-package attempt surfaces ModuleNotFoundError w/ name, next avoids it
  3. unfixable -> needs_review after exactly max_attempts
  4. infinite loop -> timed_out
"""

import json

import pytest

from codefix.llm import LLMResult
from codefix.pipeline import run_fix
from codefix.toolkit import InProcessToolkit


class ScriptedLLM:
    """
    Fake LLMCaller. Returns the PM response for PM prompts and the next Dev
    response for Dev prompts. Identifies the agent by a marker in the prompt.
    """

    def __init__(self, pm_payload: dict, dev_codes: list[str]):
        self._pm_text = json.dumps(pm_payload)
        self._dev_codes = dev_codes
        self._dev_i = 0

    async def __call__(self, prompt: str) -> LLMResult:
        if "PM agent" in prompt:
            return LLMResult(text=self._pm_text, tokens_used=50, tokens_in=40, tokens_out=10)
        code = self._dev_codes[min(self._dev_i, len(self._dev_codes) - 1)]
        self._dev_i += 1
        return LLMResult(text=code, tokens_used=80, tokens_in=60, tokens_out=20)


class RouterFromLLM:
    """Adapts a ScriptedLLM to the router.generate() interface run_fix expects."""

    def __init__(self, llm: ScriptedLLM):
        self._llm = llm

    async def generate(self, provider, prompt, api_key=None, model_name=None):
        r = await self._llm(prompt)
        return {"text": r.text, "tokens_used": r.tokens_used}


async def _run(pm_payload, dev_codes, **kw):
    router = RouterFromLLM(ScriptedLLM(pm_payload, dev_codes))
    return await run_fix(
        router=router,
        provider="gemini",
        model="gemini-2.0-flash",
        toolkit=InProcessToolkit(),
        **kw,
    )


# --- AC #1: simple bug ------------------------------------------------------

@pytest.mark.asyncio
async def test_simple_indexerror_passes():
    final = await _run(
        pm_payload={
            "diagnosis": "range(len(lst)+1) walks one index past the end.",
            "check_script": "assert total([1, 2, 3]) == 6",
        },
        dev_codes=["def total(lst):\n    return sum(lst)\n"],
        original_code=(
            "def total(lst):\n"
            "    s = 0\n"
            "    for i in range(len(lst) + 1):\n"
            "        s += lst[i]\n"
            "    return s\n"
            "print(total([1, 2, 3]))\n"
        ),
        error_message="IndexError: list index out of range",
    )
    assert final["status"] == "passed"
    assert final["attempts"] == 1
    assert final["qa_result"]["passed"] is True
    assert final["metrics"]["tokens_total"] > 0
    assert final["metrics"]["time_s"] >= 0
    assert "estimated_co2_grams" in final["metrics"]


# --- AC #2: missing package, then recovery ----------------------------------

@pytest.mark.asyncio
async def test_missing_package_detected_then_avoided():
    final = await _run(
        pm_payload={
            "diagnosis": "leftpad is not defined.",
            "check_script": "assert pad('hi') == '   hi'",
        },
        dev_codes=[
            # attempt 1: uses a package that is NOT installed
            "import leftpad\ndef pad(s):\n    return leftpad.left(s, 5)\n",
            # attempt 2: stdlib only
            "def pad(s):\n    return s.rjust(5)\n",
        ],
        original_code="def pad(s):\n    return leftpad(s, 5)\nprint(pad('hi'))\n",
        error_message="NameError: name 'leftpad' is not defined",
    )
    assert final["status"] == "passed"
    assert final["attempts"] == 2
    # The first attempt's QA record must name the missing package.
    first = final["attempt_log"][0]
    assert first["qa_result"]["passed"] is False
    assert "leftpad" in first["qa_result"]["stderr"]
    # And missing_package was surfaced at some point.
    assert any("leftpad" in (a["qa_result"]["reason"] + a["qa_result"]["stderr"])
               for a in final["attempt_log"])


# --- AC #3: unfixable -> needs_review after exactly 3 -----------------------

@pytest.mark.asyncio
async def test_unfixable_needs_review_after_three():
    final = await _run(
        pm_payload={
            "diagnosis": "wrong formula",
            "check_script": "assert total([1, 2, 3]) == 6",
        },
        dev_codes=["def total(lst):\n    return 0\n"],  # always wrong
        original_code="def total(lst):\n    return 0\nassert total([1,2,3]) == 6\n",
        error_message="AssertionError",
    )
    assert final["status"] == "needs_review"
    assert final["attempts"] == 3
    assert len(final["attempt_log"]) == 3
    assert all(a["qa_result"]["passed"] is False for a in final["attempt_log"])


# --- AC #4: infinite loop -> timed_out --------------------------------------

@pytest.mark.asyncio
async def test_infinite_loop_times_out():
    final = await _run(
        pm_payload={
            "diagnosis": "loop never terminates",
            "check_script": "assert True",
        },
        dev_codes=["while True:\n    pass\n"],
        original_code="while True:\n    pass\n",
        error_message="(hangs)",
        max_attempts=1,
        qa_timeout_s=2.0,
    )
    assert final["status"] == "needs_review"
    assert final["qa_result"]["timed_out"] is True
    assert final["qa_result"]["passed"] is False
