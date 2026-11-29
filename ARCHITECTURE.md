# PlayOS Architecture — Genesis 1.0.0

## Responsibility

PlayOS executes, tests, simulates, and contains software. It does
not design (Dreamweaver), build (Ralph5Ultra), govern (SAIL),
record shared evidence (Synapse), or secure (Aegis). It is a
laboratory for the ecosystem: nothing tested here is promoted by
PlayOS itself.

## Layers

```
API (FastAPI, main.py)
  │
  ├─ runtime/        SandboxManager · ExecutionController · ContainerRuntime
  │                   · ResourceLimiter
  ├─ isolation/      FilesystemIsolation · NetworkPolicy · ProcessIsolation
  ├─ simulation/     SimulationEnvironment · FaultInjector · ScenarioEngine
  │                   · SnapshotManager
  ├─ testing/        TestExecutor · RegressionRunner · SecurityRunner
  ├─ recovery/       CheckpointManager · RollbackSimulator
  ├─ governance/     SailAdapter (UNINTEGRATED — fails closed)
  ├─ ledger/         SynapseAdapter (UNINTEGRATED — fails closed)
  ├─ integrations/   ALIRClient (DeterministicProvider live; Apple stubs)
  └─ core            AuditLog (hash-chained) · Store (SQLite) · models
```

## Execution flow

```
create sandbox (profile, scope, limits, source read-only)
  → execute / simulate / snapshot
  → every step appends to the hash-chained audit log
  → report / evidence package (local; Synapse recording is future)
  → destroy (work tree removed; record + audit retained)
```

## Sandbox provisioning

- One directory per sandbox under `PLAYOS_SANDBOX_ROOT`:
  `src/` (read-only, 0o555/0o444) and `work/` (writable).
- Limits validated against profile caps at creation; enforced in
  the child via RLIMIT_AS / RLIMIT_CPU / RLIMIT_FSIZE / RLIMIT_NPROC
  plus a wall-clock timeout that kills the whole process group.
- Commands are argv lists (no shell). Source is statically scanned
  before execution (network imports rejected while network is
  disabled; `os.system`/`os.popen`/`subprocess` rejected always).
- Environment is scrubbed: credential-like variables and all proxy
  variables removed; `PLAYOS_SANDBOX=1`, `PLAYOS_NETWORK=off`,
  `PATH` reduced to system dirs, `HOME` set to the work dir.

## Execution profiles

| | Host | Mobile |
|---|---|---|
| Memory cap | 1024 MB | 256 MB |
| CPU cap | 120 s | 30 s |
| Disk cap | 512 MB | 512 MB |
| Timeout cap | 300 s | 300 s |
| Purpose | Full isolated build/execution on a desktop OS | Simulates iOS-class constraints: lightweight execution, local tests, replay, model-assisted analysis |

Mobile is a *simulated* profile on this VM: it applies iOS-class
resource constraints and the same isolation, but it does not execute
iOS binaries. Real iOS execution is an Apple-platform concern and is
recorded as outstanding, never claimed.

## Simulation

A fault is a deterministic precondition on the sandbox (env vars
and fixture changes), never a change to the workload's code.
Workloads observe faults through the documented `PLAYOS_FAULT*`
environment variables (see `SIMULATION_SPEC.md`). Outcomes:
`SIMULATED_PASSED`, `SIMULATED_FAILED`, `RECOVERED`,
`NOT_RECOVERED`. Fault injection requires an explicit approved
scenario record and is sandbox-only (see `FAULT_INJECTION.md`).

## Snapshots and rollback

A snapshot is a manifest of SHA-256 file hashes for `src/` and
`work/`, plus environment config, dependency versions (from
`dependencies.json` when present, otherwise recorded as absent),
and execution parameters. Snapshots are stored both as SQLite rows
and as files (manifest JSON + file copies) so a snapshot survives a
database reset. Rollback is verified by hash comparison, in dry-run
(simulate) or live (apply) mode.

## Evidence

Every sandbox run, simulation, snapshot, and fault injection
appends a hash-chained audit record (canonical JSON, SHA-256,
genesis previous hash = 64 zeroes) to the local SQLite audit log.
`GET /api/v1/sandboxes/{id}/evidence` returns those records shaped
as Synapse events with `synapse_recorded: false`. The local log is
a copy, never the shared record.

## ALIR integration

`integrations/alir_client.py` implements ALIR_SPEC v1.0:
`DeterministicProvider` (live — classifies execution outcomes and
summarizes runs from structured data; refuses free-text tasks),
and `FoundationModelsProvider`, `CoreMLProvider`, `VisionProvider`,
`SpeechProvider` as stubs (`available() == False`,
`generate()` → `UNAVAILABLE`). Every inference call is audited
(input/output hashes only). ALIR is used only for optional labelled
analysis in `/report`; it is never on the critical path of
execution, validation, hashing, or audit.

## Governance and ledger

Both adapters are explicit UNINTEGRATED stubs. SAIL: every
authorization request returns DENIED with `verification_status:
UNKNOWN`. Synapse: `record_event` returns `recorded: false`.
Privileged operations fail closed. See `KNOWN_LIMITATIONS.md`.
