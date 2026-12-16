"""
Shared LangGraph state for the Code-Fix pipeline (the "shared notebook" the
three agents read and write). Mirrors PRD section 5.
"""

from __future__ import annotations

from typing import Literal, Optional, TypedDict


class QAResult(TypedDict):
    passed: bool
    stdout: str
    stderr: str
    reason: str
    timed_out: bool


class AttemptRecord(TypedDict):
    attempt: int
    fixed_code: str
    qa_result: QAResult
    tokens_in: int
    tokens_out: int


class FixState(TypedDict, total=False):
    # --- inputs -------------------------------------------------------------
    original_code: str
    error_message: str
    expected_behavior: Optional[str]
    provider: str
    model: str

    # --- environment (from MCP, cached by the Dev agent) --------------------
    env_snapshot: Optional[dict]        # {python_version, packages: [...]}

    # --- PM agent output ----------------------------------------------------
    diagnosis: Optional[str]
    check_script: Optional[str]         # driver QA runs to decide pass/fail

    # --- Dev agent output ---------------------------------------------------
    fixed_code: Optional[str]

    # --- QA agent output ----------------------------------------------------
    qa_result: Optional[QAResult]
    qa_feedback: Optional[str]          # structured feedback for the next Dev attempt
    missing_package: Optional[str]      # set when QA detects ModuleNotFoundError

    # --- control / bookkeeping ---------------------------------------------
    attempts: int
    max_attempts: int                   # default 3
    attempt_log: list[AttemptRecord]
    metrics: dict                       # tokens_in, tokens_out, cost_usd, time_s
    status: Literal["running", "passed", "needs_review"]
