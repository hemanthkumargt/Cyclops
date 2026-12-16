"""
Proves the pipeline works over the REAL cyclops-env MCP server (stdio
subprocess), not just the in-process toolkit. This is the PRD's headline
design: QA/Dev reach the environment through MCP. Marked slow-ish because it
spawns the server process.
"""

import json

import pytest

from codefix.llm import LLMResult
from codefix.pipeline import run_fix


class RouterFromScript:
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


@pytest.mark.asyncio
async def test_pipeline_over_real_mcp_server():
    router = RouterFromScript(
        pm_payload={"diagnosis": "off by one", "check_script": "assert total([1,2,3]) == 6"},
        dev_codes=["def total(lst):\n    return sum(lst)\n"],
    )
    final = await run_fix(
        router=router,
        original_code="def total(lst):\n    return sum(lst) + 1\nassert total([1,2,3]) == 6\n",
        error_message="AssertionError",
        provider="gemini",
        model="gemini-2.0-flash",
        use_mcp=True,   # spawn the real stdio MCP server
    )
    assert final["status"] == "passed"
    assert final["qa_result"]["passed"] is True
    # env_snapshot must have been populated via the MCP tools.
    assert final["env_snapshot"]["python_version"]
    assert isinstance(final["env_snapshot"]["packages"], list)
