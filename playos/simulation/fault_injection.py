"""Fault injection: approval-gated, sandbox-only, never production.

Rules (see FAULT_INJECTION.md):

1. A fault scenario is valid only when it carries an explicit approval
   record: approved=true, an approving principal, target="sandbox",
   and a scope matching the sandbox it runs in.
2. Fault injection into anything other than a sandbox is rejected —
   there is no production target in PlayOS at all, and a request
   naming one is a governance failure, recorded as evidence.
3. Fault injection is a privileged operation: it requires SAIL
   authorization in the integrated system. In Genesis the SAIL
   adapter is UNINTEGRATED, so PlayOS additionally requires the
   explicit scenario approval above; without it the request fails
   closed (GOVERNANCE_DENIED). The approval record is NOT a SAIL
   decision and is labelled as such.
4. Every injection and every clear is written to the hash-chained
   audit log, so a fault can never be introduced silently.
"""
from __future__ import annotations

import uuid

from ..audit import utc_now
from ..errors import PlayOSError
from .environment import FAULT_TYPES


class FaultInjector:
    def __init__(self, store, audit, sail_adapter):
        self.store = store
        self.audit = audit
        self.sail_adapter = sail_adapter

    def validate_scenario(self, sandbox: dict, scenario: dict) -> dict:
        """Validate an approval record. Returns the stored scenario."""
        fault = scenario.get("fault")
        if fault not in FAULT_TYPES:
            raise PlayOSError("VALIDATION_FAILED",
                              f"unknown fault type: {fault}")
        if scenario.get("target") not in (None, "sandbox"):
            # Anything that is not the sandbox itself is out of scope.
            self.audit.append(
                "FAULT_INJECTION_REJECTED", actor_id="service:playos",
                subject_id=sandbox["sandbox_id"],
                evidence_reference=sandbox["sandbox_id"],
                payload={"fault": fault, "target": scenario.get("target"),
                         "reason": "fault injection target is not a sandbox"})
            raise PlayOSError(
                "GOVERNANCE_DENIED",
                f"fault injection target must be 'sandbox', got "
                f"'{scenario.get('target')}'")
        if not scenario.get("approved"):
            raise PlayOSError(
                "GOVERNANCE_DENIED",
                "fault injection requires an explicit approved scenario "
                "record (approved=true); none was provided")
        approved_by = (scenario.get("approved_by") or "").strip()
        if not approved_by:
            raise PlayOSError(
                "VALIDATION_FAILED",
                "approved scenario must name the approving principal")
        scope = scenario.get("scope") or ""
        if scope and scope != sandbox["scope"]:
            raise PlayOSError(
                "VALIDATION_FAILED",
                "scenario scope does not match the sandbox scope")
        record = {
            "scenario_id": str(uuid.uuid4()),
            "sandbox_id": sandbox["sandbox_id"],
            "fault": fault,
            "approved": 1,
            "approved_by": approved_by,
            "target": "sandbox",
            "scope": sandbox["scope"],
            "created_at": utc_now(),
        }
        self.store.insert_scenario(record)
        self.audit.append(
            "FAULT_SCENARIO_APPROVED", actor_id=approved_by,
            subject_id=sandbox["sandbox_id"],
            evidence_reference=record["scenario_id"],
            payload={"fault": fault, "target": "sandbox",
                     "scope": sandbox["scope"],
                     "note": "local scenario approval only; not a SAIL "
                             "decision (SAIL UNINTEGRATED in Genesis)"})
        return record

    def record_injection(self, sandbox_id: str, fault: str,
                         actor_id: str) -> None:
        self.audit.append(
            "FAULT_INJECTED", actor_id=actor_id, subject_id=sandbox_id,
            evidence_reference=sandbox_id,
            payload={"fault": fault, "target": "sandbox"})

    def record_clear(self, sandbox_id: str, fault: str,
                     actor_id: str) -> None:
        self.audit.append(
            "FAULT_CLEARED", actor_id=actor_id, subject_id=sandbox_id,
            evidence_reference=sandbox_id,
            payload={"fault": fault, "target": "sandbox"})
