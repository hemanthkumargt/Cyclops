"""
FastAPI router for Code-Fix Mode.

Mounted next to the existing quick-answer routes (see main.py). Nothing in the
original endpoints is changed; this adds POST /code-fix plus two read-only
polling endpoints.

Progress model: POST starts the pipeline as a background task and returns a
run_id immediately. The widget polls GET /code-fix/{run_id} for status/result
and GET /code-fix/{run_id}/events for the stage timeline. Polling (not SSE) is
the simpler fit for the existing request/response backend.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from typing import Literal, Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from .pipeline import run_fix


class CodeFixRequest(BaseModel):
    code: str
    error: str
    language: Literal["python"] = "python"
    expected_behavior: Optional[str] = None
    provider: Literal["gemini", "openai", "claude", "ollama"] = "gemini"
    model: Optional[str] = None


class RunHandle(BaseModel):
    run_id: str
    status: str


# In-memory run registry. Fine for the local course demo (single process); a
# production build would use Redis or a DB. Documented as such in the report.
_RUNS: dict[str, dict] = {}


def _new_run() -> str:
    run_id = "run_" + uuid.uuid4().hex[:12]
    _RUNS[run_id] = {
        "status": "running",
        "events": [{"stage": "queued", "attempt": 0, "t": time.time()}],
        "result": None,
        "error": None,
    }
    return run_id


def create_code_fix_router(router, key_manager) -> APIRouter:
    """
    Build the router, injecting the SHARED ModelRouter and KeyManager instances
    from main.py so onboarded API keys (stored per session) are reused.
    """
    api = APIRouter(tags=["code-fix"])

    def _resolve_key(provider: str, session_id: str) -> Optional[str]:
        if provider == "ollama":
            return None
        key = key_manager.get_key(session_id=session_id, provider=provider)
        if not key:
            raise HTTPException(
                status_code=401,
                detail=f"No API key on file for provider '{provider}'. Call /onboard first.",
            )
        return key

    async def _execute(run_id: str, req: CodeFixRequest, api_key: Optional[str]):
        entry = _RUNS[run_id]

        def on_event(evt: dict):
            evt = {**evt, "t": time.time()}
            entry["events"].append(evt)

        try:
            model = req.model or router.DEFAULT_MODELS[req.provider]
            final = await run_fix(
                router=router,
                original_code=req.code,
                error_message=req.error,
                provider=req.provider,
                model=model,
                api_key=api_key,
                expected_behavior=req.expected_behavior,
                on_event=on_event,
            )
            entry["result"] = _shape_response(final)
            entry["status"] = final["status"]
        except Exception as e:  # pragma: no cover - defensive
            entry["status"] = "error"
            entry["error"] = str(e)
            entry["events"].append({"stage": "error", "attempt": 0, "t": time.time()})

    @api.post("/code-fix", response_model=RunHandle, status_code=202)
    async def start_code_fix(request: CodeFixRequest, x_session_id: str = Header(...)):
        """Kick off a fix run; returns a run_id to poll."""
        api_key = _resolve_key(request.provider, x_session_id)
        run_id = _new_run()
        # Fire-and-forget on the event loop; progress is tracked in _RUNS.
        asyncio.create_task(_execute(run_id, request, api_key))
        return RunHandle(run_id=run_id, status="running")

    @api.get("/code-fix/{run_id}")
    async def get_code_fix(run_id: str):
        """Current status, and the full result once the run has finished."""
        entry = _RUNS.get(run_id)
        if not entry:
            raise HTTPException(status_code=404, detail="Unknown run_id")
        return {
            "run_id": run_id,
            "status": entry["status"],
            "result": entry["result"],
            "error": entry["error"],
        }

    @api.get("/code-fix/{run_id}/events")
    async def get_code_fix_events(run_id: str):
        """The stage timeline, for the widget's live progress line."""
        entry = _RUNS.get(run_id)
        if not entry:
            raise HTTPException(status_code=404, detail="Unknown run_id")
        return {"run_id": run_id, "status": entry["status"], "events": entry["events"]}

    return api


def _shape_response(final: dict) -> dict:
    """Map the final FixState onto the PRD section 6.6 response contract."""
    qa = final.get("qa_result") or {}
    return {
        "status": final["status"],
        "fixed_code": final.get("fixed_code"),
        "diagnosis": final.get("diagnosis"),
        "qa": {"passed": qa.get("passed", False), "reason": qa.get("reason", "")},
        "attempts": final.get("attempts", 0),
        "attempt_log": final.get("attempt_log", []),
        "metrics": final.get("metrics", {}),
    }
