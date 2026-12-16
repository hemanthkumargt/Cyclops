"""
Illustrative price table for cost metrics.

The PRD asks metrics to "compute cost with the existing price table" — but the
base Cyclops build has no price table (only the CO2 estimate in
usage_tracker.py). So we add one here rather than modifying usage_tracker.
Figures are USD per 1,000,000 tokens and are approximate/illustrative for the
course demo, exactly like the CO2 figure: good enough to compare the single-
call baseline against the 3-agent pipeline, not a billing source of truth.

The router only reports a single `tokens_used` total per call, not an
input/output split, so cost uses a blended rate per provider.
"""

from __future__ import annotations

# USD per 1M tokens, blended (input+output averaged) — illustrative.
BLENDED_USD_PER_1M = {
    "gemini": 0.30,    # gemini-2.0-flash tier
    "openai": 0.45,    # gpt-4o-mini tier
    "claude": 3.00,    # sonnet tier
    "ollama": 0.0,     # local inference, no API cost
}

DEFAULT_BLENDED_USD_PER_1M = 0.50


def estimate_cost_usd(provider: str, tokens: int) -> float:
    """Cost for `tokens` total tokens on `provider`, rounded to 6 dp."""
    rate = BLENDED_USD_PER_1M.get(provider, DEFAULT_BLENDED_USD_PER_1M)
    return round((tokens / 1_000_000) * rate, 6)
