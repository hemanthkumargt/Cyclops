"""
Environment introspection + execution, as plain Python functions.

These are the four capabilities the `cyclops-env` MCP server exposes (see
mcp_server.py). They live here as ordinary functions on purpose: the MCP
server is a thin wrapper over them, and the PRD's fallback plan (section 11)
is to call these directly in-process if MCP setup is a problem. Keeping the
logic here means the unit tests test real behaviour, not transport plumbing.
"""

from __future__ import annotations

import importlib.metadata
import sys
from typing import Optional, TypedDict

from .sandbox import ExecResult, execute_code as _execute_code


class PythonVersion(TypedDict):
    version: str
    executable: str


class Package(TypedDict):
    name: str
    version: str


class PackageAvailability(TypedDict):
    available: bool
    version: Optional[str]


def get_python_version() -> PythonVersion:
    """Interpreter version (e.g. '3.14.4') and absolute path to the binary."""
    v = sys.version_info
    return PythonVersion(
        version=f"{v.major}.{v.minor}.{v.micro}",
        executable=sys.executable,
    )


def list_installed_packages() -> list[Package]:
    """
    Installed distributions via importlib.metadata (NOT shelling out to pip,
    per the PRD). Sorted case-insensitively by name. De-duplicates names that
    metadata can report more than once.
    """
    seen: dict[str, str] = {}
    for dist in importlib.metadata.distributions():
        name = dist.metadata["Name"]
        if not name:
            continue
        # First occurrence wins; metadata can list a dist twice in odd setups.
        seen.setdefault(name, dist.version or "")
    return [
        Package(name=name, version=version)
        for name, version in sorted(seen.items(), key=lambda kv: kv[0].lower())
    ]


def check_package_available(name: str) -> PackageAvailability:
    """
    Whether a distribution named `name` is importable/installed. Uses
    importlib.metadata.version, which raises PackageNotFoundError when absent.
    """
    try:
        version = importlib.metadata.version(name)
        return PackageAvailability(available=True, version=version)
    except importlib.metadata.PackageNotFoundError:
        return PackageAvailability(available=False, version=None)


def execute_code(code: str, timeout_s: float = 10.0, stdin: Optional[str] = None) -> ExecResult:
    """Run untrusted code in the sandbox (see sandbox.py for the guarantees)."""
    return _execute_code(code=code, timeout_s=timeout_s, stdin=stdin)
