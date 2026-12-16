"""
LLM adapter: routes every agent LLM call through the EXISTING Cyclops
ModelRouter (providers/router.py), so Code-Fix Mode reuses the same multi-LLM
plumbing (Gemini / OpenAI / Claude / Ollama) as quick-answer mode.

Agents don't see the router directly. The endpoint binds provider/model/key
into a single async `LLMCaller` and injects it, so agents stay provider-
agnostic and are trivial to fake in tests.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Awaitable, Callable, Optional

# An LLMCaller takes a prompt and returns an LLMResult.
LLMCaller = Callable[[str], Awaitable["LLMResult"]]


@dataclass
class LLMResult:
    text: str
    tokens_used: int          # router's reported total for this call
    # Best-effort input/output split (router doesn't provide one). char/4 is a
    # rough token proxy; good enough for the per-fix metrics, documented as such.
    tokens_in: int = 0
    tokens_out: int = 0


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def make_llm_caller(router, provider: str, model: str, api_key: Optional[str]) -> LLMCaller:
    """
    Bind the shared ModelRouter into a one-arg async caller for the agents.
    `router` is an existing providers.router.ModelRouter instance.
    """
    async def call(prompt: str) -> LLMResult:
        result = await router.generate(
            provider=provider,
            prompt=prompt,
            api_key=api_key,
            model_name=model,
        )
        text = result["text"]
        total = int(result.get("tokens_used", 0) or 0)
        tin = _estimate_tokens(prompt)
        tout = _estimate_tokens(text)
        # Prefer the router's real total; use it as tokens_used, and keep the
        # char-based in/out split only as a breakdown.
        return LLMResult(text=text, tokens_used=total or (tin + tout), tokens_in=tin, tokens_out=tout)

    return call


# --- structured output helpers ---------------------------------------------

_JSON_BLOCK = re.compile(r"\{.*\}", re.DOTALL)


def extract_json(text: str) -> Optional[dict]:
    """
    Pull a JSON object out of an LLM response, tolerating ```json fences and
    surrounding prose. Returns None if nothing parses — the caller decides
    whether to re-ask (PRD section 11: one automatic re-ask on malformed output).
    """
    # Strip code fences if present.
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    candidate = fenced.group(1) if fenced else None
    if candidate is None:
        m = _JSON_BLOCK.search(text)
        candidate = m.group(0) if m else None
    if candidate is None:
        return None
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        return None


def extract_code(text: str) -> str:
    """
    Pull a Python code block out of an LLM response. If the model wrapped the
    code in a ```python fence, return its contents; otherwise return the text
    as-is (stripped), assuming the model returned bare code as instructed.
    """
    fenced = re.search(r"```(?:python|py)?\s*(.*?)```", text, re.DOTALL)
    if fenced:
        return fenced.group(1).strip()
    return text.strip()
