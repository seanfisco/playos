"""Checkpoints: labelled snapshots used for recovery.

A checkpoint is a snapshot with kind="checkpoint". It is the only
snapshot kind the rollback simulator will restore from. Creating a
checkpoint does not change sandbox state.
"""
from __future__ import annotations


class CheckpointManager:
    def __init__(self, snapshot_manager):
        self.snapshots = snapshot_manager

    def create_checkpoint(self, sandbox: dict, label: str,
                          params: dict | None = None,
                          actor_id: str = "agent:muse") -> dict:
        return self.snapshots.create_snapshot(
            sandbox, label, kind="checkpoint", params=params,
            actor_id=actor_id)

    def list_checkpoints(self, sandbox_id: str) -> list[dict]:
        return [s for s in
                self.snapshots.store.list_snapshots(sandbox_id)
                if s["kind"] == "checkpoint"]
