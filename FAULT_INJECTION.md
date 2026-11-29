# PlayOS Fault Injection — Genesis 1.0.0

## Rules (non-negotiable)

1. **Approved scenarios only.** A fault scenario is valid only when
   it carries an explicit approval record: `approved: true`, an
   approving principal (`approved_by`), `target: "sandbox"`, and a
   `scope` matching the sandbox it runs in. Without it the request
   fails closed with `GOVERNANCE_DENIED`.
2. **Sandbox only. Never production.** There is no production target
   in PlayOS at all. A scenario naming any other target is rejected
   with `GOVERNANCE_DENIED`, and the rejection itself is recorded
   as a `FAULT_INJECTION_REJECTED` audit event.
3. **Approval is not authorization.** The scenario approval record
   is a local record of who approved this test scenario. It is NOT
   a SAIL decision and is labelled as such in the audit log. In the
   integrated system, fault injection is additionally a privileged
   operation requiring SAIL authorization; in Genesis SAIL is
   UNINTEGRATED, so the explicit scenario approval is the gate that
   exists, and it is never presented as a SAIL decision.
4. **Every injection and every clear is audited.** `FAULT_INJECTED`
   and `FAULT_CLEARED` events go to the hash-chained audit log. A
   fault can never be introduced silently, and preconditions are
   always restored (`clear()` runs whether or not recovery was
   requested).
5. **Injection touches only the sandbox.** Faults change sandbox
   environment variables and sandbox fixture files (see
   `SIMULATION_SPEC.md`). They never modify the workload's code,
   never touch another sandbox, and never touch the host.

## Scenario record

```json
{
  "fault": "dependency_failure",
  "approved": true,
  "approved_by": "human:sean",
  "target": "sandbox",
  "scope": "test:playos",
  "recovery": true
}
```

Stored in the `scenarios` table with a `scenario_id`, the sandbox
id, and the creation time. The simulation record references it.

## What fault injection cannot do

- It cannot inject a fault into a production environment (none exists
  in PlayOS).
- It cannot bypass SAIL: in Genesis there is no SAIL connection, so
  no privileged operation that requires SAIL can proceed at all.
- It cannot hide itself: injection, execution under fault, clearing,
  and the simulation outcome are all audit events.
- It cannot change the workload: the workload's source is read-only
  during the run.
