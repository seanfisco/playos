"""Hash-chained local audit log.

Implements CONTRACTS.md section 5 (audit record) and section 2
(canonical JSON, SHA-256). This is PlayOS's LOCAL audit copy. It is
not a ledger: the shared historical evidence foundation is Synapse
Ledger, and the Synapse adapter is UNINTEGRATED in Genesis, so these
records are exposed as an evidence package for later recording
(see ledger/synapse_adapter.py). Corrections are new records, never
rewrites. No LLM determines integrity — verification is a deterministic
hash-chain recompute.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def canonical(obj) -> bytes:
    """Canonical JSON bytes per CONTRACTS.md section 2."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


GENESIS_PREVIOUS_HASH = "0" * 64


class AuditLog:
    """Append-only, hash-chained audit log backed by the SQLite store."""

    def __init__(self, store):
        self.store = store

    def append(self, event_type: str, actor_id: str, subject_id: str,
               evidence_reference: str = "", payload: dict | None = None) -> dict:
        last = self.store.last_audit_event()
        previous_hash = last["event_hash"] if last else GENESIS_PREVIOUS_HASH
        record = {
            "event_id": str(uuid.uuid4()),
            "event_type": event_type,
            "actor_id": actor_id,
            "subject_id": subject_id,
            "evidence_reference": evidence_reference,
            "payload": payload or {},
            "previous_hash": previous_hash,
            "created_at": utc_now(),
        }
        record["event_hash"] = sha256_hex(canonical(
            {k: v for k, v in record.items()}))
        self.store.insert_audit(record)
        return record

    def verify_chain(self) -> dict:
        """Deterministically recompute every hash and link.

        Returns {"valid": bool, "checked": int, "first_bad_event_id": str|None,
        "reason": str|None}. A broken chain invalidates everything after
        the break; verification never repairs anything.
        """
        events = self.store.list_audit()
        previous_hash = GENESIS_PREVIOUS_HASH
        for event in events:
            if event["previous_hash"] != previous_hash:
                return {"valid": False, "checked": events.index(event),
                        "first_bad_event_id": event["event_id"],
                        "reason": "previous_hash link broken"}
            recomputed = sha256_hex(canonical(
                {k: v for k, v in event.items() if k != "event_hash"}))
            if recomputed != event["event_hash"]:
                return {"valid": False, "checked": events.index(event),
                        "first_bad_event_id": event["event_id"],
                        "reason": "event_hash does not recompute"}
            previous_hash = event["event_hash"]
        return {"valid": True, "checked": len(events),
                "first_bad_event_id": None, "reason": None}
