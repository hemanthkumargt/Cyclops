"""
Standalone smoke-test client for the cyclops-env MCP server.

Spawns the server over stdio (exactly as the backend will), lists its tools,
and calls each one, printing the results. This verifies the MCP transport end
to end, separately from the unit tests which call the functions directly.

Run:  python -m codefix.scripts.mcp_smoke_client
"""

import asyncio
import json
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main() -> int:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "codefix.mcp_server"],
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            tools = await session.list_tools()
            names = [t.name for t in tools.tools]
            print("Tools exposed:", names)
            expected = {
                "get_python_version",
                "list_installed_packages",
                "check_package_available",
                "execute_code",
            }
            assert expected.issubset(set(names)), f"missing tools: {expected - set(names)}"

            def show(label, result):
                payload = result.structuredContent or {
                    "text": [c.text for c in result.content]
                }
                print(f"\n== {label} ==")
                print(json.dumps(payload, indent=2)[:600])

            show("get_python_version", await session.call_tool("get_python_version", {}))
            show("check_package_available(fastapi)",
                 await session.call_tool("check_package_available", {"name": "fastapi"}))
            show("check_package_available(nope-xyz)",
                 await session.call_tool("check_package_available", {"name": "nope-xyz"}))
            show("execute_code(print)",
                 await session.call_tool("execute_code", {"code": "print('from sandbox', 6*7)"}))
            show("execute_code(timeout)",
                 await session.call_tool("execute_code",
                                         {"code": "while True: pass", "timeout_s": 1}))

            pkgs = await session.call_tool("list_installed_packages", {})
            count = len((pkgs.structuredContent or {}).get("result", []))
            print(f"\n== list_installed_packages == ({count} packages)")

    print("\nMCP smoke test: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
