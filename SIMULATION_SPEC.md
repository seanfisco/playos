# PlayOS Simulation Specification — Genesis 1.0.0

## Purpose

Simulate failures deterministically so a workload's behaviour under
degraded conditions can be observed and recorded — without ever
touching production (there is no production target in PlayOS).

## Fault types

| Fault | Precondition applied to the sandbox |
|---|---|
| `dependency_failure` | Fixture `dependency.txt` removed; `PLAYOS_FAULT_DEPENDENCY=missing` |
| `service_interruption` | `PLAYOS_SERVICE_AVAILABLE=0` |
| `network_interruption` | `PLAYOS_NETWORK=off` (and source re-scanned for network imports) |
| `database_failure` | Fixture `fixture.db` removed; `PLAYOS_DB_AVAILABLE=0` |
| `invalid_input` | Malformed `input.json` placed in `work/`; `PLAYOS_INPUT_VALID=0` |
| `resource_exhaustion` | Memory limit shrunk to 32 MB for this run |
| `recovery` | Not a fault on its own — the second phase of a scenario (clear the fault, re-run) |

A fault is a *precondition*, never a change to the workload's code.
Workloads observe faults through the documented environment
variables:

- `PLAYOS_FAULT` — the active fault name.
- `PLAYOS_FAULT_DEPENDENCY`, `PLAYOS_SERVICE_AVAILABLE`,
  `PLAYOS_DB_AVAILABLE`, `PLAYOS_INPUT_VALID` — per-fault signals.

A workload that ignores a fault passes under it; a workload that
fails, fails. The fault is real, not staged: `resource_exhaustion`
actually shrinks the limit, and a workload that stays within 32 MB
passes.

## Outcome semantics

| Status | Meaning |
|---|---|
| `SIMULATED_PASSED` | Workload exited 0 under the fault — it handled the failure (or the fault did not affect it) |
| `SIMULATED_FAILED` | Workload exited non-zero / timed out under the fault, no recovery requested |
| `RECOVERED` | Workload failed under the fault, then exited 0 after the fault was cleared |
| `NOT_RECOVERED` | Workload still failed after the fault was cleared |

When recovery is requested but the faulted run passed, recovery is
`NOT_NEEDED` and no re-run happens.

## Steps recorded

Every simulation records its steps in order: `inject_fault`,
`execute_under_fault`, `clear_fault` (always — preconditions are
restored even when recovery is not requested), and
`execute_after_recovery` when a recovery re-run happens. Each step
carries the execution id, return code, and timeout flag. The whole
simulation is a hash-chained audit event (`SIMULATION_COMPLETED`).

## Simulation vs execution

- Execution (`/execute`) runs a command and records the outcome.
- Simulation (`/simulate`) runs a command *under a fault* and
  records the outcome *of the workload under that fault*, plus the
  recovery behaviour. Simulation never changes anything outside its
  own sandbox, and its preconditions are always cleared afterwards
  (verified by the `FAULT_CLEARED` audit event).

## Determinism

Same sandbox state + same scenario + same command = same outcome.
No randomness, no wall-clock dependence in the outcome (durations
are recorded but do not affect the status), no model involvement.
