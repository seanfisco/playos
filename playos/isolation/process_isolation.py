"""Process isolation for the local restricted sandbox.

- Each execution runs in its own process group (``start_new_session``)
  so a timeout kills the whole group, not just the direct child.
- POSIX resource limits are applied in the child before exec
  (see runtime/resource_limiter.py).
- stdout/stderr are captured, never streamed to the host terminal.
- The child never inherits the parent's environment (see
  isolation/network_policy.clean_env).

This is process-level isolation, not container isolation. A hostile
process that escapes the Python-level restrictions is not contained
by a namespace here — see SANDBOX_SECURITY.md.
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from ..runtime.resource_limiter import ResourceLimits, build_preexec_fn


class ProcessResult:
    def __init__(self, returncode: int | None, stdout: str, stderr: str,
                 timed_out: bool = False, duration_ms: int = 0):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
        self.timed_out = timed_out
        self.duration_ms = duration_ms

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.timed_out


def run_isolated(command: list[str], cwd: Path, env: dict[str, str],
                 limits: ResourceLimits, timeout_seconds: int) -> ProcessResult:
    """Run ``command`` (argv tokens, no shell) in an isolated process group.

    On timeout the whole process group is killed (SIGKILL), so
    grandchildren cannot outlive the sandbox execution.
    """
    started = time.monotonic()
    proc = subprocess.Popen(
        command,
        cwd=str(cwd),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
        preexec_fn=build_preexec_fn(limits),
    )
    try:
        stdout, stderr = proc.communicate(timeout=timeout_seconds)
        return ProcessResult(
            proc.returncode, stdout, stderr, False,
            int((time.monotonic() - started) * 1000))
    except subprocess.TimeoutExpired as exc:
        kill_process_group(proc.pid)
        try:
            stdout, stderr = proc.communicate(timeout=5)
        except Exception:
            stdout, stderr = "", ""
        return ProcessResult(
            -1, stdout or "", stderr or "", True,
            int((time.monotonic() - started) * 1000))


def kill_process_group(pid: int) -> None:
    """Best-effort kill of a process group (used by tests / cleanup)."""
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        pass


def python_executable() -> str:
    return sys.executable
