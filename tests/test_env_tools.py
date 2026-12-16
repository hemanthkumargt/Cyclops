"""
Unit tests for the cyclops-env MCP tools (codefix/env_tools.py) and the
sandbox they delegate to (codefix/sandbox.py).

We test the plain functions directly rather than over the MCP transport: the
MCP server is a thin wrapper over these, so testing here exercises the real
behaviour (introspection + sandboxed execution) without stdio plumbing.
"""

import os
import sys
import textwrap

from codefix import env_tools


# --- get_python_version -----------------------------------------------------

def test_get_python_version_matches_runtime():
    info = env_tools.get_python_version()
    v = sys.version_info
    assert info["version"] == f"{v.major}.{v.minor}.{v.micro}"
    assert info["executable"] == sys.executable
    assert os.path.exists(info["executable"])


# --- list_installed_packages ------------------------------------------------

def test_list_installed_packages_shape_and_sorting():
    pkgs = env_tools.list_installed_packages()
    assert isinstance(pkgs, list) and len(pkgs) > 0
    assert all(set(p.keys()) == {"name", "version"} for p in pkgs)
    # pytest is obviously installed (we're running under it).
    names_lower = {p["name"].lower() for p in pkgs}
    assert "pytest" in names_lower
    # Sorted case-insensitively.
    lowers = [p["name"].lower() for p in pkgs]
    assert lowers == sorted(lowers)
    # No duplicate names.
    assert len(names_lower) == len(pkgs)


# --- check_package_available ------------------------------------------------

def test_check_package_available_present():
    result = env_tools.check_package_available("pytest")
    assert result["available"] is True
    assert result["version"]


def test_check_package_available_absent():
    result = env_tools.check_package_available("this-package-does-not-exist-xyz")
    assert result["available"] is False
    assert result["version"] is None


# --- execute_code: happy path ----------------------------------------------

def test_execute_code_success():
    result = env_tools.execute_code("print('hello'); print(2 + 2)")
    assert result["exit_code"] == 0
    assert result["timed_out"] is False
    assert "hello" in result["stdout"]
    assert "4" in result["stdout"]
    assert result["duration_s"] >= 0


def test_execute_code_nonzero_exit_on_exception():
    result = env_tools.execute_code("raise ValueError('boom')")
    assert result["exit_code"] != 0
    assert result["timed_out"] is False
    assert "ValueError" in result["stderr"]
    assert "boom" in result["stderr"]


# --- execute_code: timeout (AC #4) ------------------------------------------

def test_execute_code_timeout_is_killed():
    # Infinite loop must be killed by the wall-clock timeout, not hang the test.
    result = env_tools.execute_code("while True:\n    pass", timeout_s=1.0)
    assert result["timed_out"] is True
    assert result["exit_code"] is None
    assert result["duration_s"] < 10  # killed promptly, not left running


def test_execute_code_timeout_kills_child_processes():
    # A child that spawns its own sleeping grandchild must still be reaped
    # (process-GROUP kill), i.e. we don't leak and we still report timed_out.
    code = textwrap.dedent(
        """
        import subprocess, sys, time
        subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
        while True:
            time.sleep(0.1)
        """
    )
    result = env_tools.execute_code(code, timeout_s=1.0)
    assert result["timed_out"] is True


# --- execute_code: stdin ----------------------------------------------------

def test_execute_code_reads_stdin():
    result = env_tools.execute_code("import sys; print(sys.stdin.read().upper())", stdin="abc")
    assert result["exit_code"] == 0
    assert "ABC" in result["stdout"]


# --- execute_code: output cap -----------------------------------------------

def test_execute_code_output_is_capped():
    # Print far more than the 20 KB cap; result must be truncated, not unbounded.
    result = env_tools.execute_code("print('x' * 1_000_000)")
    assert result["exit_code"] == 0
    assert len(result["stdout"]) < 100 * 1024
    assert "truncated" in result["stdout"]


# --- execute_code: no secrets leak into the child (PRD section 7) -----------

def test_execute_code_does_not_forward_api_keys(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret-should-not-leak")
    monkeypatch.setenv("CYCLOPS_ENCRYPTION_KEY", "super-secret")
    code = textwrap.dedent(
        """
        import os
        print('OPENAI_API_KEY' in os.environ)
        print('CYCLOPS_ENCRYPTION_KEY' in os.environ)
        """
    )
    result = env_tools.execute_code(code)
    assert result["exit_code"] == 0
    assert result["stdout"].count("False") == 2


def test_execute_code_runs_in_isolated_tempdir():
    # The child's cwd must be a throwaway dir, not the project directory.
    result = env_tools.execute_code("import os; print(os.getcwd())")
    assert result["exit_code"] == 0
    assert "cyclops_sandbox_" in result["stdout"]
    # And that dir is cleaned up afterwards.
    leaked = result["stdout"].strip().splitlines()[-1]
    assert not os.path.exists(leaked)
