"""
EnvToolkit: how the Dev and QA agents reach environment introspection and
sandboxed execution.

Two implementations:
  - MCPToolkit: talks to the `cyclops-env` MCP server over stdio (the PRD's
    intended design — tools behind a clean MCP interface).
  - InProcessToolkit: calls codefix/env_tools.py directly (the PRD section 11
    fallback, and what the unit tests use — no subprocess MCP server needed).

Both expose the same async methods, so agents don't know or care which is in
use. `build_default_toolkit()` tries MCP and falls back to in-process.
"""

from __future__ import annotations

import sys
from typing import Optional, Protocol

from . import env_tools


class EnvToolkit(Protocol):
    async def get_python_version(self) -> dict: ...
    async def list_installed_packages(self) -> list[dict]: ...
    async def check_package_available(self, name: str) -> dict: ...
    async def execute_code(self, code: str, timeout_s: float = 10.0,
                           stdin: Optional[str] = None) -> dict: ...


class InProcessToolkit:
    """Direct, in-process calls to env_tools. Simple and dependency-free."""

    async def get_python_version(self) -> dict:
        return dict(env_tools.get_python_version())

    async def list_installed_packages(self) -> list[dict]:
        return [dict(p) for p in env_tools.list_installed_packages()]

    async def check_package_available(self, name: str) -> dict:
        return dict(env_tools.check_package_available(name))

    async def execute_code(self, code: str, timeout_s: float = 10.0,
                           stdin: Optional[str] = None) -> dict:
        return dict(env_tools.execute_code(code=code, timeout_s=timeout_s, stdin=stdin))


class MCPToolkit:
    """
    Connects to the cyclops-env MCP server (spawned over stdio) via
    langchain-mcp-adapters, and routes the four calls through it.

    Used as an async context manager so the stdio session is opened once per
    pipeline run and torn down cleanly:

        async with MCPToolkit() as tk:
            await tk.execute_code(...)
    """

    def __init__(self, python_executable: Optional[str] = None):
        self._python = python_executable or sys.executable
        self._stack = None
        self._session = None

    async def __aenter__(self) -> "MCPToolkit":
        from contextlib import AsyncExitStack
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        self._stack = AsyncExitStack()
        params = StdioServerParameters(
            command=self._python,
            args=["-m", "codefix.mcp_server"],
        )
        read, write = await self._stack.enter_async_context(stdio_client(params))
        self._session = await self._stack.enter_async_context(ClientSession(read, write))
        await self._session.initialize()
        return self

    async def __aexit__(self, *exc):
        if self._stack is not None:
            await self._stack.aclose()
        self._session = None
        self._stack = None

    async def _call(self, name: str, args: dict):
        import json
        result = await self._session.call_tool(name, args)
        if result.structuredContent:
            # FastMCP wraps non-dict returns under {"result": ...}.
            sc = result.structuredContent
            return sc.get("result", sc)
        # Fall back to parsing the text content block.
        text = "".join(c.text for c in result.content if hasattr(c, "text"))
        return json.loads(text)

    async def get_python_version(self) -> dict:
        return await self._call("get_python_version", {})

    async def list_installed_packages(self) -> list[dict]:
        return await self._call("list_installed_packages", {})

    async def check_package_available(self, name: str) -> dict:
        return await self._call("check_package_available", {"name": name})

    async def execute_code(self, code: str, timeout_s: float = 10.0,
                           stdin: Optional[str] = None) -> dict:
        return await self._call("execute_code",
                                {"code": code, "timeout_s": timeout_s, "stdin": stdin})
