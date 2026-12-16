"""
UsageTracker: tracks per-session token usage and response times,
and estimates the CO2 footprint of each query using published
per-1000-token energy estimates for transformer inference.
"""

from collections import defaultdict
from datetime import datetime

# Rough published estimate: ~0.0003 kg CO2 per 1000 tokens for a mid-size
# transformer inference call on cloud infra. Used as an illustrative figure
# in the UI, not a precise measurement.
CO2_GRAMS_PER_1000_TOKENS = 0.3


class UsageTracker:
    def __init__(self):
        self._sessions = defaultdict(lambda: {"total_tokens": 0, "queries": 0, "by_provider": defaultdict(int)})

    def log(self, session_id: str, provider: str, tokens: int):
        session = self._sessions[session_id]
        session["total_tokens"] += tokens
        session["queries"] += 1
        session["by_provider"][provider] += tokens
        session["last_query_at"] = datetime.utcnow().isoformat()

    def estimate_co2(self, tokens: int) -> float:
        return round((tokens / 1000) * CO2_GRAMS_PER_1000_TOKENS, 4)

    def get_summary(self, session_id: str) -> dict:
        session = self._sessions.get(session_id)
        if not session:
            return {"session_id": session_id, "total_tokens": 0, "queries": 0, "estimated_co2_grams": 0}

        return {
            "session_id": session_id,
            "total_tokens": session["total_tokens"],
            "queries": session["queries"],
            "by_provider": dict(session["by_provider"]),
            "estimated_co2_grams": self.estimate_co2(session["total_tokens"]),
        }
