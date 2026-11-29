"""Rollback simulator: verify that a checkpoint restores state.

Two modes:

- simulate (dry run, default): restore the checkpoint files into a
  temporary directory and verify the hashes match the checkpoint
  manifest. The live sandbox is NOT touched.
- apply: restore the checkpoint files into the sandbox work/src
  trees (read-only bits are restored afterwards for src/), then
  verify the live manifest matches. The restore itself is recorded
  in the audit log.

Outcome is REPRODUCED (hashes match) or MISMATCH (they do not).
A mismatch is evidence, never silently repaired.
"""
from __future__ import annotations

import hashlib
import shutil
import tempfile
from pathlib import Path

from ..errors import PlayOSError
from ..isolation.filesystem_isolation import (
    hash_tree, make_readonly_tree, make_writable_tree)


class RollbackSimulator:
    def __init__(self, store, audit, snapshot_manager, sandbox_root: Path):
        self.store = store
        self.audit = audit
        self.snapshots = snapshot_manager
        self.sandbox_root = Path(sandbox_root)

    def _copies_dir(self, snapshot_id: str) -> Path:
        return self.snapshots.snapshot_dir / snapshot_id

    def simulate(self, sandbox: dict, checkpoint_id: str,
                 actor_id: str = "agent:muse") -> dict:
        """Dry-run restore into a temp dir; verify hashes match."""
        snap = self.store.get_snapshot(checkpoint_id)
        if snap is None or snap["kind"] != "checkpoint":
            raise PlayOSError("NOT_FOUND",
                              f"checkpoint not found: {checkpoint_id}")
        copies = self._copies_dir(checkpoint_id)
        with tempfile.TemporaryDirectory(prefix="playos-rollback-") as tmp:
            tmp_path = Path(tmp)
            mismatches = self._restore_and_verify(snap, copies, tmp_path)
        status = "REPRODUCED" if not mismatches else "MISMATCH"
        self.audit.append(
            "ROLLBACK_SIMULATED", actor_id=actor_id,
            subject_id=sandbox["sandbox_id"],
            evidence_reference=checkpoint_id,
            payload={"checkpoint_id": checkpoint_id, "status": status,
                     "mismatches": mismatches, "mode": "simulate"})
        return {"checkpoint_id": checkpoint_id, "status": status,
                "mismatches": mismatches, "mode": "simulate"}

    def apply(self, sandbox: dict, checkpoint_id: str,
              actor_id: str = "agent:muse") -> dict:
        """Restore the checkpoint into the live sandbox, then verify."""
        snap = self.store.get_snapshot(checkpoint_id)
        if snap is None or snap["kind"] != "checkpoint":
            raise PlayOSError("NOT_FOUND",
                              f"checkpoint not found: {checkpoint_id}")
        if snap["sandbox_id"] != sandbox["sandbox_id"]:
            raise PlayOSError(
                "VALIDATION_FAILED",
                "checkpoint belongs to a different sandbox")
        copies = self._copies_dir(checkpoint_id)
        root = self.sandbox_root / sandbox["sandbox_id"]
        mismatches = self._restore_and_verify(snap, copies, root)
        # Restore read-only bits on src/ after the restore.
        src_dir = root / "src"
        if src_dir.exists():
            make_readonly_tree(src_dir)
        status = "REPRODUCED" if not mismatches else "MISMATCH"
        self.audit.append(
            "ROLLBACK_APPLIED", actor_id=actor_id,
            subject_id=sandbox["sandbox_id"],
            evidence_reference=checkpoint_id,
            payload={"checkpoint_id": checkpoint_id, "status": status,
                     "mismatches": mismatches, "mode": "apply"})
        return {"checkpoint_id": checkpoint_id, "status": status,
                "mismatches": mismatches, "mode": "apply"}

    def _restore_and_verify(self, snap: dict, copies: Path,
                            target_root: Path) -> list[dict]:
        """Copy checkpoint file copies into target, then verify hashes.

        File copies are stored under ``snapshots/<snapshot_id>/src``
        and ``.../work`` by SnapshotManager at creation time.
        """
        mismatches: list[dict] = []
        for area in ("src", "work"):
            area_copies = copies / area
            area_target = target_root / area
            if area_copies.exists():
                if area_target.exists():
                    make_writable_tree(area_target)
                    shutil.rmtree(area_target)
                shutil.copytree(area_copies, area_target)
            current = hash_tree(area_target) if area_target.exists() else {}
            recorded = snap["manifest"].get(area, {})
            for rel in sorted(set(current) | set(recorded)):
                if rel not in recorded:
                    mismatches.append({"area": area, "file": rel,
                                       "reason": "added since checkpoint"})
                elif rel not in current:
                    mismatches.append({"area": area, "file": rel,
                                       "reason": "missing after restore"})
                elif current[rel] != recorded[rel]:
                    mismatches.append({"area": area, "file": rel,
                                       "reason": "hash mismatch after restore"})
        return mismatches
