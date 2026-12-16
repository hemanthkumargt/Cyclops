"""
Evaluation harness (PRD milestone 7): single-call baseline vs the 3-agent
pipeline, over the demo bug set. Emits a Markdown table with, per snippet:
attempts, tokens, cost, time, pass/fail — for both approaches.

Scoring is INDEPENDENT of either approach: each candidate fix is concatenated
with the snippet's canonical check (snippets.py) and executed in the sandbox.
Pass = exit 0 and no timeout. This is apples-to-apples.

Run against a real provider:
    python -m codefix.demo.evaluate --provider ollama --model llama3
    CYCLOPS_API_KEY=... python -m codefix.demo.evaluate --provider gemini --model gemini-2.0-flash

Validate the harness offline (no LLM; uses a scripted oracle router):
    python -m codefix.demo.evaluate --stub
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import time

from .. import env_tools
from ..llm import extract_code, make_llm_caller
from ..pipeline import run_fix
from ..pricing import estimate_cost_usd
from .snippets import SNIPPETS, DemoSnippet

BASELINE_PROMPT = """You are a Python bug fixer (single-shot baseline). Fix the \
following code so it works correctly. Return ONLY the full corrected Python \
code, nothing else.

Buggy code:
```python
{code}
```

Error:
{error}

Expected behaviour: {expected}
"""


def score(candidate_code: str, check: str, timeout_s: float = 6.0) -> bool:
    """Run candidate + canonical check in the sandbox; pass = clean exit 0."""
    script = candidate_code + "\n\n" + check
    r = env_tools.execute_code(script, timeout_s=timeout_s)
    return (r["exit_code"] == 0) and not r["timed_out"]


async def eval_baseline(router, provider, model, api_key, snip: DemoSnippet) -> dict:
    llm = make_llm_caller(router, provider, model, api_key)
    start = time.time()
    result = await llm(BASELINE_PROMPT.format(
        code=snip.code, error=snip.error, expected=snip.expected_behavior))
    elapsed = time.time() - start
    fixed = extract_code(result.text)
    passed = score(fixed, snip.check)
    tokens = result.tokens_used
    return {
        "passed": passed,
        "attempts": 1,
        "tokens": tokens,
        "cost": estimate_cost_usd(provider, tokens),
        "time_s": round(elapsed, 2),
    }


async def eval_pipeline(router, provider, model, api_key, snip: DemoSnippet,
                        max_attempts: int) -> dict:
    final = await run_fix(
        router=router,
        original_code=snip.code,
        error_message=snip.error,
        provider=provider,
        model=model,
        api_key=api_key,
        expected_behavior=snip.expected_behavior,
        max_attempts=max_attempts,
        qa_timeout_s=6.0,
    )
    # Independent scoring against the canonical check (not the PM's own check).
    passed = score(final.get("fixed_code") or "", snip.check)
    m = final.get("metrics", {})
    return {
        "passed": passed,
        "status": final["status"],
        "attempts": final.get("attempts", 0),
        "tokens": m.get("tokens_total", 0),
        "cost": m.get("cost_usd", 0.0),
        "time_s": m.get("time_s", 0.0),
    }


def render_table(rows: list[dict]) -> str:
    out = []
    out.append("| Snippet | Category | Baseline | Base tok | Base $ | Base t | "
               "Pipeline | Attempts | Pipe tok | Pipe $ | Pipe t |")
    out.append("|---|---|---|---|---|---|---|---|---|---|---|")
    bp = pp = 0
    for r in rows:
        b, p = r["baseline"], r["pipeline"]
        bp += b["passed"]
        pp += p["passed"]
        out.append(
            f"| {r['name']} | {r['category']} | "
            f"{'PASS' if b['passed'] else 'FAIL'} | {b['tokens']} | ${b['cost']:.6f} | {b['time_s']}s | "
            f"{'PASS' if p['passed'] else 'FAIL'} | {p['attempts']} | {p['tokens']} | ${p['cost']:.6f} | {p['time_s']}s |"
        )
    n = len(rows)
    out.append("")
    out.append(f"**Baseline pass rate: {bp}/{n} — Pipeline pass rate: {pp}/{n}**")
    return "\n".join(out)


async def main_async(args) -> int:
    if args.stub:
        router = _OracleRouter()
        provider, model, api_key = "ollama", "stub", None
        banner = "> Generated with `--stub` (scripted oracle, NOT a real LLM). " \
                 "Token/cost/time figures are illustrative; run against a real " \
                 "provider for report numbers.\n"
    else:
        from providers.router import ModelRouter
        router = ModelRouter()
        provider = args.provider
        model = args.model or router.DEFAULT_MODELS[provider]
        api_key = None if provider == "ollama" else os.environ.get(args.key_env)
        if provider != "ollama" and not api_key:
            print(f"ERROR: set {args.key_env} for provider '{provider}'.")
            return 1
        banner = f"> Provider: **{provider}** / model: `{model}`\n"

    rows = []
    for snip in SNIPPETS:
        print(f"Evaluating {snip.name} ...")
        baseline = await eval_baseline(router, provider, model, api_key, snip)
        pipeline = await eval_pipeline(router, provider, model, api_key, snip, args.max_attempts)
        rows.append({"name": snip.name, "category": snip.category,
                     "baseline": baseline, "pipeline": pipeline})

    table = render_table(rows)
    report = f"# Code-Fix Mode — Evaluation\n\n{banner}\n{table}\n"
    print("\n" + table + "\n")

    out_path = os.path.join(os.path.dirname(__file__), "results.md")
    with open(out_path, "w") as fh:
        fh.write(report)
    print(f"Wrote {out_path}")
    return 0


# --- offline oracle router (for --stub) ------------------------------------

class _OracleRouter:
    """
    Scripted router for offline harness validation. Detects which snippet a
    prompt refers to and returns the canonical correct fix (for Dev/baseline)
    or a PM JSON (for PM). NOT a real model.
    """

    DEFAULT_MODELS = {"ollama": "stub"}

    _FIXES = {
        "range(len(lst) + 1)": "def total(lst):\n    return sum(lst)\n",
        "2 * math.pi * r": "import math\ndef area(r):\n    return math.pi * r * r\n",
        "math.sqrt(a * a + b * b)": "import math\ndef hyp(a, b):\n    return math.sqrt(a*a + b*b)\n",
        "acc=[]": "def collect(x, acc=None):\n    if acc is None:\n        acc = []\n    acc.append(x)\n    return acc\n",
        "while n > 0:": "def countdown(n):\n    while n > 0:\n        n -= 1\n    return 'done'\n",
        "np.mean": "import statistics\ndef mean(xs):\n    return float(statistics.mean(xs))\n",
    }
    _CHECKS = {s.code: s.check for s in SNIPPETS}

    def _fix_for(self, prompt: str) -> str:
        for marker, fix in self._FIXES.items():
            if marker in prompt:
                return fix
        return "# could not identify snippet\n"

    def _check_for(self, prompt: str) -> str:
        for code, check in self._CHECKS.items():
            if code.strip().splitlines()[0] in prompt:
                return check
        return "assert True\n"

    async def generate(self, provider, prompt, api_key=None, model_name=None):
        if "PM agent" in prompt:
            payload = {"diagnosis": "Scripted oracle diagnosis.",
                       "check_script": self._check_for(prompt)}
            return {"text": json.dumps(payload), "tokens_used": 60}
        return {"text": self._fix_for(prompt), "tokens_used": 90}


def main() -> int:
    p = argparse.ArgumentParser(description="Code-Fix evaluation: baseline vs pipeline")
    p.add_argument("--provider", default="ollama")
    p.add_argument("--model", default=None)
    p.add_argument("--key-env", default="CYCLOPS_API_KEY",
                   help="env var holding the API key (non-ollama providers)")
    p.add_argument("--max-attempts", type=int, default=3)
    p.add_argument("--stub", action="store_true", help="offline harness validation")
    args = p.parse_args()
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    raise SystemExit(main())
