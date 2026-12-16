"""
Milestone 5: integration test for the /code-fix endpoints.

Mounts the code-fix router on a throwaway FastAPI app with a FAKE router and
key manager (no real LLM calls, real sandbox), drives it over ASGI, and polls
the run to completion — exercising the POST + both polling endpoints and the
section 6.6 response shape.
"""

import asyncio
import json

import httpx
import pytest
from fastapi import FastAPI

from codefix.api import create_code_fix_router


class FakeRouter:
    DEFAULT_MODELS = {"gemini": "gemini-2.0-flash", "openai": "gpt-4o-mini",
                      "claude": "claude-sonnet-4-5", "ollama": "llama3"}

    def __init__(self, pm_payload, dev_codes):
        self._pm = json.dumps(pm_payload)
        self._dev = dev_codes
        self._i = 0

    async def generate(self, provider, prompt, api_key=None, model_name=None):
        if "PM agent" in prompt:
            return {"text": self._pm, "tokens_used": 50}
        code = self._dev[min(self._i, len(self._dev) - 1)]
        self._i += 1
        return {"text": code, "tokens_used": 80}


class FakeKeyManager:
    def get_key(self, session_id, provider):
        return "fake-key"


def _app(router):
    app = FastAPI()
    app.include_router(create_code_fix_router(router, FakeKeyManager()))
    return app


async def _poll(client, run_id, timeout=20):
    for _ in range(int(timeout / 0.1)):
        r = await client.get(f"/code-fix/{run_id}")
        body = r.json()
        if body["status"] != "running":
            return body
        await asyncio.sleep(0.1)
    raise AssertionError("run did not finish in time")


@pytest.mark.asyncio
async def test_code_fix_endpoint_happy_path():
    router = FakeRouter(
        pm_payload={"diagnosis": "off by one", "check_script": "assert total([1,2,3]) == 6"},
        dev_codes=["def total(lst):\n    return sum(lst)\n"],
    )
    app = _app(router)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
        r = await client.post(
            "/code-fix",
            headers={"X-Session-Id": "s1"},
            json={
                "code": "def total(lst):\n    s=0\n    for i in range(len(lst)+1):\n        s+=lst[i]\n    return s\nprint(total([1,2,3]))\n",
                "error": "IndexError",
                "provider": "gemini",
            },
        )
        assert r.status_code == 202
        run_id = r.json()["run_id"]

        body = await _poll(client, run_id)
        assert body["status"] == "passed"
        result = body["result"]
        # section 6.6 contract
        assert set(result) >= {"status", "fixed_code", "diagnosis", "qa", "attempts",
                               "attempt_log", "metrics"}
        assert result["qa"]["passed"] is True
        assert result["metrics"]["tokens_total"] > 0

        # events endpoint shows the stage timeline
        ev = (await client.get(f"/code-fix/{run_id}/events")).json()
        stages = [e["stage"] for e in ev["events"]]
        assert "diagnosing" in stages and "writing_fix" in stages and "verifying" in stages
        assert "done" in stages


@pytest.mark.asyncio
async def test_code_fix_requires_key_for_non_ollama():
    class NoKeyKM:
        def get_key(self, session_id, provider):
            return None

    app = FastAPI()
    app.include_router(create_code_fix_router(FakeRouter({}, [""]), NoKeyKM()))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
        r = await client.post("/code-fix", headers={"X-Session-Id": "s1"},
                              json={"code": "x", "error": "e", "provider": "openai"})
        assert r.status_code == 401


@pytest.mark.asyncio
async def test_unknown_run_id_is_404():
    app = _app(FakeRouter({}, [""]))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
        assert (await client.get("/code-fix/nope")).status_code == 404
