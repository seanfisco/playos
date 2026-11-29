"""SAIL adapter — UNINTEGRATED stub, failing closed.

SAIL is the sole governance authority (INTEGRATION_CONTRACT.md
section 0.1). In Genesis 1.0.0 PlayOS has no live connection to SAIL,
so this adapter reports UNINTEGRATED and every authorization request
is DENIED. A service that cannot reach SAIL denies (contract
section 5). This stub never invents a decision, a lease, or an
approval, and it never authorizes PlayOS to authorize itself.
"""
from __future__ import annotations


class SailAdapter:
    """Explicit UNINTEGRATED stub. All methods fail closed."""

    service = "sail"
    integration_status_value = "UNINTEGRATED"

    def integration_status(self) -> dict:
        return {
            "service": "sail",
            "status": "UNINTEGRATED",
            "detail": "No live SAIL connection in Genesis 1.0.0. "
                      "All authorization requests are denied until the "
                      "Phase 2 integration is approved and tested.",
            "verification_status": "UNKNOWN",
        }

    def request_authorization(self, principal_id: str, capability: str,
                              resource_scope: list[str]) -> dict:
        """Always DENIED while UNINTEGRATED. Never approves anything."""
        return {
            "decision": "DENIED",
            "decision_id": None,
            "principal_id": principal_id,
            "capability": capability,
            "resource_scope": resource_scope,
            "verification_status": "UNKNOWN",
            "reason": "SAIL UNINTEGRATED: cannot verify authorization; "
                      "failing closed",
            "error_code": "GOVERNANCE_DENIED",
        }

    def check_lease(self, lease: dict) -> dict:
        """A lease that cannot be verified is treated as absent: DENY."""
        return {
            "valid": False,
            "reason": "SAIL UNINTEGRATED: lease cannot be verified",
            "verification_status": "UNKNOWN",
        }
