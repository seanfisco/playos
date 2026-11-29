"""Sandbox manager: provisioning, lifecycle, and destruction.

Provisioning enforces, at creation time:

- Profile limits (host vs mobile caps — see resource_limiter).
- Network disabled by default; enabling it is privileged and fails
  closed while SAIL is UNINTEGRATED (see network_policy).
- A declared scope is required for every sandbox.
- Source files are written read-only under ``src/``; ``work/`` is
  the only writable area.
- The runtime actually used is recorded on the sandbox record so a
  local-restricted run can never be mistaken for a Docker run.

Destruction removes the work tree but keeps the sandbox record and
its audit history: evidence is never deleted with the sandbox
(offline requirement 11).
"""
from __future__ import annotations

import shutil
import uuid
from pathlib import Path

from ..audit import utc_now
from ..errors import PlayOSError
from ..isolation.filesystem_isolation import (
    hash_tree, make_readonly_tree, make_writable_tree,
    resolve_within, sandbox_root)
from ..isolation.network_policy import check_network_request
from ..runtime.resource_limiter import validate_limits


class SandboxManager:
    def __init__(self, store, audit, sandbox_root_base: Path, sail_adapter):
        self.store = store
        self.audit = audit
        self.base = Path(sandbox_root_base)
        self.base.mkdir(parents=True, exist_ok=True)
        self.sail_adapter = sail_adapter

    def create(self, spec: dict, actor_id: str = "agent:muse") -> dict:
        profile = spec.get("profile", "host")
        if profile not in ("host", "mobile"):
            raise PlayOSError("VALIDATION_FAILED",
                              f"unknown profile: {profile}")
        limits = validate_limits(
            profile,
            spec.get("cpu_seconds", 60),
            spec.get("memory_mb", 256),
            spec.get("disk_mb", 256),
            spec.get("timeout_seconds", 30))
        check_network_request(bool(spec.get("network_enabled", False)),
                              self.sail_adapter)
        scope = (spec.get("scope") or "").strip()
        if not scope:
            raise PlayOSError("VALIDATION_FAILED",
                              "a declared scope is required for every sandbox")
        name = (spec.get("name") or "").strip()
        if not name:
            raise PlayOSError("VALIDATION_FAILED", "name is required")
        source_files = spec.get("source_files") or {}
        for rel in source_files:
            if Path(rel).is_absolute() or ".." in Path(rel).parts:
                raise PlayOSError(
                    "VALIDATION_FAILED",
                    f"source file path escapes src/: {rel}")
        sandbox_id = str(uuid.uuid4())
        root = sandbox_root(self.base, sandbox_id)
        src_dir = root / "src"
        work_dir = root / "work"
        src_dir.mkdir(parents=True)
        work_dir.mkdir(parents=True)
        source_hash = None
        if source_files:
            for rel, content in sorted(source_files.items()):
                target = resolve_within(src_dir, rel)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
            make_readonly_tree(src_dir)
            source_hash = self._tree_hash(src_dir)
        now = utc_now()
        rec = {
            "sandbox_id": sandbox_id,
            "name": name,
            "profile": profile,
            "scope": scope,
            "status": "CREATED",
            "cpu_seconds": limits.cpu_seconds,
            "memory_mb": limits.memory_mb,
            "disk_mb": limits.disk_mb,
            "timeout_seconds": limits.timeout_seconds,
            "network_enabled": 0,
            "runtime": "local-restricted",
            "command": spec.get("command"),
            "source_hash": source_hash,
            "created_at": now,
            "updated_at": now,
        }
        self.store.insert_sandbox(rec)
        self.audit.append(
            "SANDBOX_CREATED", actor_id=actor_id, subject_id=sandbox_id,
            evidence_reference=sandbox_id,
            payload={"name": name, "profile": profile, "scope": scope,
                     "runtime": "local-restricted",
                     "limits": {"cpu_seconds": limits.cpu_seconds,
                                "memory_mb": limits.memory_mb,
                                "disk_mb": limits.disk_mb,
                                "timeout_seconds": limits.timeout_seconds},
                     "source_hash": source_hash})
        return self.store.get_sandbox(sandbox_id)

    @staticmethod
    def _tree_hash(tree: Path) -> str:
        from ..audit import canonical, sha256_hex
        return sha256_hex(canonical(hash_tree(tree)))

    def get(self, sandbox_id: str) -> dict:
        rec = self.store.get_sandbox(sandbox_id)
        if rec is None:
            raise PlayOSError("NOT_FOUND", f"sandbox not found: {sandbox_id}")
        return rec

    def list(self) -> list[dict]:
        return self.store.list_sandboxes()

    def destroy(self, sandbox_id: str, actor_id: str = "agent:muse") -> dict:
        sandbox = self.get(sandbox_id)
        if sandbox["status"] == "DESTROYED":
            raise PlayOSError("CONFLICT", "sandbox already destroyed")
        root = sandbox_root(self.base, sandbox_id)
        if root.exists():
            make_writable_tree(root)
            shutil.rmtree(root)
        self.store.update_sandbox(sandbox_id, status="DESTROYED")
        self.audit.append(
            "SANDBOX_DESTROYED", actor_id=actor_id, subject_id=sandbox_id,
            evidence_reference=sandbox_id,
            payload={"name": sandbox["name"],
                     "note": "work tree removed; record and audit history retained"})
        return self.store.get_sandbox(sandbox_id)

    def work_dir(self, sandbox_id: str) -> Path:
        return sandbox_root(self.base, sandbox_id) / "work"

    def src_dir(self, sandbox_id: str) -> Path:
        return sandbox_root(self.base, sandbox_id) / "src"
