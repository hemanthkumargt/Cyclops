"""
Sandboxed execution of untrusted (LLM-generated) Python code.

This is the v1 safety bar described in PRD section 7. It is *process-level*
isolation, not a container. Honestly: a determined escape is possible. The
guarantees we actually provide:

  - Runs in a throwaway subprocess, in a fresh temp directory that is deleted
    afterwards (so the code can't see or clobber the project).
  - Hard wall-clock timeout with a process-GROUP kill, so a child that spawns
    its own children (or an infinite loop) still dies.
  - Output captured and capped (default 20 KB each for stdout/stderr) so a
    runaway `print` loop can't exhaust memory on our side.
  - CPU-time and address-space rlimits where the OS honours them
    (Linux always, macOS partially).
  - A minimal environment: the child gets PATH and little else, and
    explicitly NO API keys.

Stronger isolation (Docker, `--network none`, seccomp) is future work and is
called out as such in the report.
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from typing import Optional, TypedDict

# How much of each stream we keep. A buggy fix can print forever; we only need
# enough to diagnose, and we must not let the child OOM our own process.
MAX_OUTPUT_BYTES = 20 * 1024  # 20 KB

# Resource caps applied inside the child before it execs Python. Best-effort:
# some of these are not enforced on macOS, which we note rather than rely on.
CPU_SECONDS_LIMIT = 15          # CPU time (separate from wall clock)
ADDRESS_SPACE_LIMIT = 512 * 1024 * 1024  # 512 MB virtual memory


class ExecResult(TypedDict):
    exit_code: Optional[int]
    stdout: str
    stderr: str
    timed_out: bool
    duration_s: float


def _truncate(data: bytes) -> str:
    """Decode and cap a captured stream, flagging truncation."""
    if len(data) > MAX_OUTPUT_BYTES:
        head = data[:MAX_OUTPUT_BYTES].decode("utf-8", errors="replace")
        return head + f"\n...[truncated, {len(data)} bytes total]"
    return data.decode("utf-8", errors="replace")


def _apply_rlimits() -> None:
    """
    Run in the child, after fork, before exec. Caps CPU time and address space
    where supported. Wrapped defensively because `resource` limits raise on
    platforms/values that don't support them, and a failure here must not
    crash the child before it even runs the code.
    """
    try:
        import resource
    except ImportError:  # not POSIX
        return
    for res, limit in (
        (getattr(resource, "RLIMIT_CPU", None), CPU_SECONDS_LIMIT),
        (getattr(resource, "RLIMIT_AS", None), ADDRESS_SPACE_LIMIT),
    ):
        if res is None:
            continue
        try:
            resource.setrlimit(res, (limit, limit))
        except (ValueError, OSError):
            # macOS rejects RLIMIT_AS in some configs; skip rather than fail.
            pass


def _child_env() -> dict:
    """Minimal environment for the child. Deliberately drops API keys."""
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "PYTHONDONTWRITEBYTECODE": "1",
        # Ensure UTF-8 so decoding is predictable regardless of host locale.
        "PYTHONIOENCODING": "utf-8",
        "LANG": "C.UTF-8",
    }
    # Explicitly do NOT forward CYCLOPS_*, *_API_KEY, OPENAI_*, etc.
    return env


def execute_code(
    code: str,
    timeout_s: float = 10.0,
    stdin: Optional[str] = None,
) -> ExecResult:
    """
    Execute `code` as a standalone Python script in an isolated subprocess.

    Returns exit_code (None if the process was killed by the timeout),
    captured stdout/stderr, a timed_out flag, and wall-clock duration.
    Never raises on the child's behalf: a crashing script is a normal result,
    reported via exit_code/stderr, not an exception.
    """
    workdir = tempfile.mkdtemp(prefix="cyclops_sandbox_")
    script_path = os.path.join(workdir, "snippet.py")
    try:
        with open(script_path, "w", encoding="utf-8") as fh:
            fh.write(code)

        start = time.time()
        # start_new_session=True puts the child in its own process group so we
        # can kill the whole group (child + any grandchildren) on timeout.
        proc = subprocess.Popen(
            [sys.executable, "-I", script_path],  # -I: isolated, ignore env/site
            cwd=workdir,
            stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=_child_env(),
            start_new_session=True,
            preexec_fn=_apply_rlimits if os.name == "posix" else None,
        )

        timed_out = False
        try:
            out, err = proc.communicate(
                input=stdin.encode("utf-8") if stdin is not None else None,
                timeout=timeout_s,
            )
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_group(proc)
            # Reap and collect whatever was buffered before the kill.
            try:
                out, err = proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                out, err = b"", b""

        duration = time.time() - start

        return ExecResult(
            exit_code=None if timed_out else proc.returncode,
            stdout=_truncate(out or b""),
            stderr=_truncate(err or b""),
            timed_out=timed_out,
            duration_s=round(duration, 3),
        )
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def _kill_group(proc: subprocess.Popen) -> None:
    """Kill the child's whole process group; escalate SIGTERM -> SIGKILL."""
    try:
        pgid = os.getpgid(proc.pid)
    except ProcessLookupError:
        return
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(pgid, sig)
        except ProcessLookupError:
            return
        # Give SIGTERM a brief moment before escalating to SIGKILL.
        for _ in range(10):
            if proc.poll() is not None:
                return
            time.sleep(0.05)
