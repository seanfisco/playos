"""Snapshot engine: reproducible, verifiable state captures.

A snapshot records, for one sandbox at one moment:

- manifest: relative path -> SHA-256 for every file under src/ and
  work/ (symlinks recorded by target, never followed).
- env_config: profile, runtime, limits, network policy, and the
  sandbox scope — never secret values.
- params: the execution parameters the snapshot was taken under
  (command, entrypoint, fault, timeout).
- dependency versions: read from ``dependencies.json`` in src/ when
  present (a JSON object of name -> version); otherwise recorded as
  an empty object with ``source: "none"`` — never invented.

Verification recomputes the manifest and reports the first mismatch.
Comparison of two snapshots reports added / removed / changed files
and any env_config or params differences. Snapshots are stored as
files under the project snapshots directory AND as rows in SQLite,
so a snapshot survives a database reset and vice versa.
"""
from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path

from ..audit import utc_now
from ..errors import PlayOSError
from ..isolation.filesystem_isolation import hash_tree


class SnapshotManager:
    def __init__(self, store, audit, sandbox_root: Path,
                 snapshot_dir: Path):
        self.store = store
        self.audit = audit
        self.sandbox_root = sandbox_root
        self.snapshot_dir = Path(snapshot_dir)
        self.snapshot_dir.mkdir(parents=True, exist_ok=True)

    def _sandbox_dirs(self, sandbox: dict) -> dict[str, Path]:
        root = self.sandbox_root / sandbox["sandbox_id"]
        return {"src": root / "src", "work": root / "work"}

    def _dependency_versions(self, src_dir: Path) -> dict:
        dep_file = src_dir / "dependencies.json"
        if not dep_file.is_file():
            return {"source": "none", "versions": {}}
        try:
            data = json.loads(dep_file.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return {"source": "dependencies.json",
                        "versions": {}, "error": "not an object"}
            return {"source": "dependencies.json",
                    "versions": {str(k): str(v) for k, v in data.items()}}
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            return {"source": "dependencies.json", "versions": {},
                    "error": f"unparsable: {exc}"}

    def create_snapshot(self, sandbox: dict, label: str, kind: str = "snapshot",
                        params: dict | None = None,
                        actor_id: str = "agent:muse") -> dict:
        if sandbox["status"] == "DESTROYED":
            raise PlayOSError("CONFLICT", "sandbox is destroyed")
        dirs = self._sandbox_dirs(sandbox)
        manifest: dict[str, dict[str, str]] = {}
        for area, path in dirs.items():
            manifest[area] = hash_tree(path) if path.exists() else {}
        env_config = {
            "profile": sandbox["profile"],
            "runtime": sandbox["runtime"],
            "scope": sandbox["scope"],
            "network_enabled": bool(sandbox["network_enabled"]),
            "limits": {"cpu_seconds": sandbox["cpu_seconds"],
                       "memory_mb": sandbox["memory_mb"],
                       "disk_mb": sandbox["disk_mb"],
                       "timeout_seconds": sandbox["timeout_seconds"]},
            "dependency_versions": self._dependency_versions(dirs["src"]),
        }
        snapshot_id = str(uuid.uuid4())
        record = {
            "snapshot_id": snapshot_id,
            "sandbox_id": sandbox["sandbox_id"],
            "label": label,
            "kind": kind,
            "manifest": manifest,
            "env_config": env_config,
            "params": params or {},
            "created_at": utc_now(),
        }
        audit_rec = self.audit.append(
            "SNAPSHOT_CREATED", actor_id=actor_id,
            subject_id=sandbox["sandbox_id"],
            evidence_reference=snapshot_id,
            payload={"snapshot_id": snapshot_id, "label": label,
                     "kind": kind,
                     "file_count": sum(len(v) for v in manifest.values())})
        record["audit_event_id"] = audit_rec["event_id"]
        self.store.insert_snapshot(record)
        # File copy of the snapshot for survival across DB resets.
        (self.snapshot_dir / f"{snapshot_id}.json").write_text(
            json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")
        # File copies of the trees, so rollback can restore contents
        # (the manifest alone only proves hashes, it cannot restore).
        copies_root = self.snapshot_dir / snapshot_id
        for area, path in dirs.items():
            if path.exists():
                shutil.copytree(path, copies_root / area)
        return record

    def verify_snapshot(self, snapshot_id: str) -> dict:
        """Recompute the live manifest and compare with the snapshot.

        Returns {"valid": bool, "mismatches": [...]}. A mismatch is
        evidence of change, not an error to be repaired silently.
        """
        snap = self.store.get_snapshot(snapshot_id)
        if snap is None:
            raise PlayOSError("NOT_FOUND", f"snapshot not found: {snapshot_id}")
        sandbox = self.store.get_sandbox(snap["sandbox_id"])
        if sandbox is None or sandbox["status"] == "DESTROYED":
            return {"valid": False, "snapshot_id": snapshot_id,
                    "mismatches": [{"reason": "sandbox missing or destroyed"}]}
        dirs = self._sandbox_dirs(sandbox)
        mismatches: list[dict] = []
        for area, path in dirs.items():
            current = hash_tree(path) if path.exists() else {}
            recorded = snap["manifest"].get(area, {})
            for rel in sorted(set(current) | set(recorded)):
                if rel not in recorded:
                    mismatches.append({"area": area, "file": rel,
                                       "reason": "added since snapshot"})
                elif rel not in current:
                    mismatches.append({"area": area, "file": rel,
                                       "reason": "removed since snapshot"})
                elif current[rel] != recorded[rel]:
                    mismatches.append({"area": area, "file": rel,
                                       "reason": "content changed since snapshot"})
        return {"valid": not mismatches, "snapshot_id": snapshot_id,
                "mismatches": mismatches}

    def compare_snapshots(self, snapshot_a: str, snapshot_b: str) -> dict:
        """Deterministic diff between two snapshots of one sandbox."""
        a = self.store.get_snapshot(snapshot_a)
        b = self.store.get_snapshot(snapshot_b)
        if a is None or b is None:
            raise PlayOSError("NOT_FOUND", "one or both snapshots not found")
        if a["sandbox_id"] != b["sandbox_id"]:
            raise PlayOSError(
                "VALIDATION_FAILED",
                "snapshots belong to different sandboxes")
        diff: dict[str, list] = {"added": [], "removed": [], "changed": []}
        for area in ("src", "work"):
            ma, mb = a["manifest"].get(area, {}), b["manifest"].get(area, {})
            for rel in sorted(set(ma) | set(mb)):
                if rel not in ma:
                    diff["added"].append(f"{area}/{rel}")
                elif rel not in mb:
                    diff["removed"].append(f"{area}/{rel}")
                elif ma[rel] != mb[rel]:
                    diff["changed"].append(f"{area}/{rel}")
        env_diff = {k: {"a": a["env_config"].get(k), "b": b["env_config"].get(k)}
                    for k in set(a["env_config"]) | set(b["env_config"])
                    if a["env_config"].get(k) != b["env_config"].get(k)}
        return {"snapshot_a": snapshot_a, "snapshot_b": snapshot_b,
                "diff": diff, "env_config_diff": env_diff}
