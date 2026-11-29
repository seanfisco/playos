"""Execution controller.

Runs a command inside a sandbox and records the outcome as evidence:

- The command is an argv list (no shell). A single string is rejected.
- Source files are statically scanned before execution when network
  is disabled (network imports and banned execution primitives).
- Timeout, memory, CPU, disk, and process-count limits are enforced
  by the runtime.
- Every execution produces a hash-chained audit record, including
  failures and timeouts — no loss of evidence when an operation fails
  (offline requirement 11).
- ALIR is never consulted here: execution is deterministic and runs
  whether or not any model is available (offline requirement 12,
  ALIR_SPEC section 6 rule 13).
"""
from __future__ import annotations

import os
import uuid
from pathlib import Path

from ..audit import utc_now
from ..errors import PlayOSError
from ..isolation.filesystem_isolation import (
    dir_size_bytes, hash_tree, resolve_within)
from ..isolation.network_policy import (
    scan_source_for_banned_execution, scan_source_for_network)
from ..isolation.process_isolation import python_executable
from ..runtime.container_runtime import default_runtime
from ..runtime.resource_limiter import ResourceLimits


class ExecutionController:
    def __init__(self, store, audit, sandbox_root: Path):
        self.store = store
        self.audit = audit
        self.sandbox_root = sandbox_root
        self.runtime = default_runtime()

    def _work_dir(self, sandbox: dict) -> Path:
        return resolve_within(self.sandbox_root, sandbox["sandbox_id"]) / "work"

    def _src_dir(self, sandbox: dict) -> Path:
        return resolve_within(self.sandbox_root, sandbox["sandbox_id"]) / "src"

    def _scan_entrypoint(self, sandbox: dict, entrypoint: str) -> None:
        src = resolve_within(self._src_dir(sandbox), entrypoint)
        if not src.is_file():
            raise PlayOSError("NOT_FOUND",
                              f"entrypoint not found in sandbox src/: {entrypoint}")
        text = src.read_text(encoding="utf-8", errors="replace")
        if not sandbox["network_enabled"]:
            banned = scan_source_for_network(text)
            if banned:
                raise PlayOSError(
                    "VALIDATION_FAILED",
                    f"source uses network imports while network is disabled: {banned}",
                    detail={"banned_imports": banned})
        banned_exec = scan_source_for_banned_execution(text)
        if banned_exec:
            raise PlayOSError(
                "VALIDATION_FAILED",
                f"source uses banned execution primitives: {banned_exec}",
                detail={"banned_execution": banned_exec})

    def _scan_all_source(self, sandbox: dict) -> None:
        """Scan every .py file under src/ before any execution."""
        src_dir = self._src_dir(sandbox)
        if not src_dir.exists():
            return
        for path in sorted(src_dir.rglob("*.py")):
            self._scan_entrypoint(sandbox, path.relative_to(src_dir).as_posix())

    def resolve_command(self, sandbox: dict, command, entrypoint) -> list[str]:
        """Resolve the argv list to run inside the sandbox."""
        if command is not None:
            if isinstance(command, str) or not command:
                raise PlayOSError(
                    "VALIDATION_FAILED",
                    "command must be a non-empty list of argv tokens (no shell)")
            if command[0] == "python":
                command = [python_executable()] + command[1:]
            return list(command)
        if entrypoint is not None:
            self._scan_entrypoint(sandbox, entrypoint)
            src = resolve_within(self._src_dir(sandbox), entrypoint)
            return [python_executable(), str(src)]
        if sandbox.get("command"):
            return list(sandbox["command"])
        raise PlayOSError(
            "VALIDATION_FAILED",
            "no command, entrypoint, or sandbox default command given")

    def execute(self, sandbox: dict, command=None, entrypoint=None,
                timeout_seconds: int | None = None, fault: str | None = None,
                env_extra: dict | None = None,
                actor_id: str = "agent:muse") -> dict:
        if sandbox["status"] == "DESTROYED":
            raise PlayOSError("CONFLICT", "sandbox is destroyed")
        argv = self.resolve_command(sandbox, command, entrypoint)
        # Scan all source before running anything from this sandbox.
        self._scan_all_source(sandbox)
        limits = ResourceLimits(
            cpu_seconds=sandbox["cpu_seconds"],
            memory_mb=sandbox["memory_mb"],
            disk_mb=sandbox["disk_mb"],
            timeout_seconds=timeout_seconds or sandbox["timeout_seconds"])
        work_dir = self._work_dir(sandbox)
        env = dict(os.environ)
        env["HOME"] = str(work_dir)
        if env_extra:
            env.update(env_extra)
        started = utc_now()
        self.store.update_sandbox(sandbox["sandbox_id"], status="RUNNING")
        result = self.runtime.run(argv, work_dir, env, limits,
                                  limits.timeout_seconds)
        finished = utc_now()
        duration_ms = result.duration_ms
        # Post-run disk check: work dir must stay within the disk limit.
        disk_used = dir_size_bytes(work_dir)
        disk_exceeded = disk_used > sandbox["disk_mb"] * 1024 * 1024
        execution_id = str(uuid.uuid4())
        audit_rec = self.audit.append(
            "EXECUTION_COMPLETED" if result.ok else "EXECUTION_FAILED",
            actor_id=actor_id, subject_id=sandbox["sandbox_id"],
            evidence_reference=execution_id,
            payload={"execution_id": execution_id,
                     "command": argv,
                     "returncode": result.returncode,
                     "timed_out": result.timed_out,
                     "duration_ms": duration_ms,
                     "fault": fault,
                     "disk_used_bytes": disk_used,
                     "disk_exceeded": disk_exceeded,
                     "runtime": self.runtime.runtime_id})
        self.store.insert_execution({
            "execution_id": execution_id,
            "sandbox_id": sandbox["sandbox_id"],
            "command": argv,
            "returncode": result.returncode,
            "timed_out": result.timed_out,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "fault": fault,
            "started_at": started,
            "finished_at": finished,
            "duration_ms": duration_ms,
            "audit_event_id": audit_rec["event_id"],
        })
        self.store.update_sandbox(
            sandbox["sandbox_id"],
            status="COMPLETED" if result.ok else "FAILED")
        return {
            "execution_id": execution_id,
            "sandbox_id": sandbox["sandbox_id"],
            "command": argv,
            "returncode": result.returncode,
            "timed_out": result.timed_out,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "duration_ms": duration_ms,
            "fault": fault,
            "audit_event_id": audit_rec["event_id"],
        }
