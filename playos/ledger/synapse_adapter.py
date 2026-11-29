"""Synapse Ledger adapter — UNINTEGRATED stub, failing closed.

Synapse Ledger is the one shared historical evidence foundation
(INTEGRATION_CONTRACT.md section 0.2). In Genesis 1.0.0 PlayOS has
no live connection to Synapse, so this adapter records nothing
remotely and reports UNINTEGRATED. PlayOS keeps its own hash-chained
local audit log (see audit.py); that log is the local copy, never
the shared record.

``evidence_package()`` returns PlayOS audit records in Synapse event
shape (CONTRACTS.md section 2) so they can be recorded in Synapse
later, once the integration is approved — with ``synapse_recorded``
always false in Genesis, so no run can be mistaken for recorded.
"""
from __future__ import annotations


class SynapseAdapter:
    """Explicit UNINTEGRATED stub. Records nothing remotely."""

    service = "synapse-ledger"
    integration_status_value = "UNINTEGRATED"

    def __init__(self, store):
        self.store = store

    def integration_status(self) -> dict:
        return {
            "service": "synapse-ledger",
            "status": "UNINTEGRATED",
            "detail": "No live Synapse connection in Genesis 1.0.0. "
                      "Evidence is held in the local hash-chained audit "
                      "log only, and is exposed for later recording.",
            "verification_status": "UNKNOWN",
        }

    def record_event(self, event: dict) -> dict:
        """Attempt to record an event in Synapse. Always fails closed."""
        return {
            "recorded": False,
            "synapse_event_id": None,
            "status": "UNINTEGRATED",
            "reason": "Synapse UNINTEGRATED: event held locally only",
        }

    def evidence_package(self, subject_id: str | None = None) -> dict:
        """Local audit records shaped as Synapse events, ready to record.

        ``synapse_recorded`` is false for every record in Genesis.
        """
        events = self.store.list_audit(subject_id)
        package = []
        for event in events:
            package.append({
                "event_id": event["event_id"],
                "event_type": event["event_type"],
                "source_id": "service:playos",
                "actor_id": event["actor_id"],
                "timestamp": event["created_at"],
                "payload": event["payload"],
                "previous_hash": event["previous_hash"],
                "event_hash": event["event_hash"],
                "schema_version": "1.0",
                "synapse_recorded": False,
            })
        return {"events": package, "count": len(package),
                "synapse_recorded": False}
