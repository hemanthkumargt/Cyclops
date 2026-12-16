"""
`cyclops-env` MCP server (stdio transport).

A thin wrapper over codefix/env_tools.py that exposes four tools to MCP
clients. The Dev and QA agents connect to this server (via
langchain-mcp-adapters) so that execution and environment introspection sit
behind one clean tool interface, and so the Dev agent is grounded in the
*real* environment instead of hallucinating which packages exist.

Run standalone:  python -m codefix.mcp_server
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from . import env_tools

mcp = FastMCP("cyclops-env")


@mcp.tool()
def get_python_version() -> dict:
    """Return the running Python interpreter's version and executable path."""
    return dict(env_tools.get_python_version())


@mcp.tool()
def list_installed_packages() -> list[dict]:
    """List installed packages as [{name, version}], from importlib.metadata."""
    return [dict(p) for p in env_tools.list_installed_packages()]


@mcp.tool()
def check_package_available(name: str) -> dict:
    """Report whether a given package is installed: {available, version?}."""
    return dict(env_tools.check_package_available(name))


@mcp.tool()
def execute_code(code: str, timeout_s: float = 10.0, stdin: str | None = None) -> dict:
    """
    Execute Python `code` in an isolated sandbox subprocess and return
    {exit_code, stdout, stderr, timed_out, duration_s}. Treats the code as
    untrusted (see codefix/sandbox.py for the isolation bar).
    """
    return dict(env_tools.execute_code(code=code, timeout_s=timeout_s, stdin=stdin))


def main() -> None:
    mcp.run()  # stdio transport by default


if __name__ == "__main__":
    main()
