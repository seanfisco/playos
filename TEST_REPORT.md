# PlayOS Test Report — Genesis 1.0.0

Date: 2026-11-29. Command: `.venv/bin/python -m pytest tests/`
Result: **47 passed, 0 failed** (9.0 s). No tests were skipped in the
final run. One warning only: a Starlette deprecation notice about
`httpx` vs `httpx2` in the test client (cosmetic, no effect).

## Coverage by area

### Sandbox isolation — `tests/test_sandbox.py` (17 tests)
- Create/get/list; scope required; unknown sandbox → 404 envelope.
- Execute hello world; entrypoint `..` escape rejected (422).
- `resolve_within` rejects `../../etc/passwd` and absolute paths.
- Source read-only: `src/` is 0o555 and files 0o444 after provisioning
  (the runtime write attempt is additionally asserted when not
  running as root; this VM runs as root, where permission bits do
  not bind — see KNOWN_LIMITATIONS.md).
- Work dir writable; snapshot sees the written file.
- Network import (`import socket`) rejected before execution (422).
- `network_enabled: true` rejected with `GOVERNANCE_DENIED` (403).
- Environment scrubbed: a `*_TOKEN` variable and `http_proxy` set in
  the parent process do not reach the child.
- Memory exhaustion: 512 MB allocation under a 128 MB limit →
  `MemoryError`, non-zero exit, failure still recorded as evidence.
- Execution timeout: 30 s sleep with a 2 s timeout → `timed_out:
  true`, process group killed.
- Limits above caps rejected (host 2048 MB; mobile 512 MB > 256 MB cap).
- Destroy removes the work tree; record and audit history survive;
  executing a destroyed sandbox → 409.
- SAIL adapter: authorization always DENIED, lease check invalid.
- Synapse adapter: `record_event` returns `recorded: false`;
  evidence package has `synapse_recorded: false` throughout.

### Simulation, snapshots, recovery — `tests/test_simulation.py` (15 tests)
- All five fault types fail a fault-aware workload
  (`SIMULATED_FAILED`): dependency, service, network, database,
  invalid input.
- `resource_exhaustion` fails a memory-hog workload
  (`SIMULATED_FAILED`).
- A fault-tolerant workload passes under a fault
  (`SIMULATED_PASSED`).
- Unapproved scenario → 403; non-sandbox target (`production`) →
  403 and a `FAULT_INJECTION_REJECTED` audit event; scope mismatch
  → 422.
- Recovery: fault-aware workload fails under the fault then recovers
  (`RECOVERED`, steps in order); an always-failing workload is
  `NOT_RECOVERED`.
- Snapshot integrity: tampering a file after a snapshot is detected
  by `verify_snapshot` (content-changed mismatch); a fresh snapshot
  verifies clean; `compare_snapshots` detects changed and added files.
- Checkpoint + rollback: dry-run rollback reproduces the checkpoint
  without touching live state; applied rollback restores the file
  and the checkpoint verifies clean afterwards.
- Regression runner: continue-on-failure runs all cases
  (2 passed / 1 failed); stop-on-failure stops after the first
  failure.
- Security runner flags a network import (HIGH) and a credential
  assignment (CRITICAL), both `verification_status: UNKNOWN`.
- Test executor parses pytest summary markers from output.

### API, ALIR, audit, offline — `tests/test_api_alir.py` (15 tests)
- `/health` and `/api/v1/version` report version 1.0.0,
  `alir_version: "1.0"`, runtime `local-restricted`,
  `docker_available: false`, SAIL/Synapse `UNINTEGRATED`,
  `offline: true`.
- Report includes executions, simulations, snapshots, audit, and a
  valid chain; ALIR analysis present, deterministic, labelled
  `INFERRED`, outcome `SUCCESS`.
- Report works with ALIR reduced to Apple stubs only (analysis
  `null`, report still 200) — ALIR is never on the critical path.
- Evidence endpoint: `synapse_recorded: false` for every record.
- Error envelope shape: `envelope_version 1.0`, `kind ERROR`,
  code, message, `correlation_id`, `retryable: false`.
- Audit chain verifies; tampering a stored record is detected.
- Apple providers (`foundation-models`, `core-ml`, `vision`,
  `speech`) are unavailable stubs: `available() == False`,
  `generate()` → `UNAVAILABLE`.
- Deterministic provider classifies SUCCESS / FAILED / TIMEOUT /
  RESOURCE_EXHAUSTED from structured inputs; refuses free-text tasks.
- Every inference call is audited (input/output hashes only, never
  raw input).
- Availability monitor reports deterministic AVAILABLE, Apple
  providers `UNAVAILABLE_NO_HARDWARE`.
- Offline: no network-capable import statements anywhere in the
  `playos/` source tree; execution works with ALIR disabled.

## Live smoke test (manual, not part of the suite)

A uvicorn server was started on 127.0.0.1:8008, exercised over HTTP
(create → execute → simulate with recovery → report → destroy),
then stopped; no server left running. Results: execute rc 0
(`smoke ok`); simulation `SIMULATED_PASSED`; report
`audit_chain_valid: true` with INFERRED analysis; destroy
`DESTROYED`. Port 8008 confirmed closed afterwards and smoke temp
files removed.

## What is NOT tested here

- Docker backend behaviour (Docker unavailable on this VM; the
  backend raises `RuntimeUnavailable` by design).
- Real iOS execution for the mobile profile (Apple hardware required).
- On-device Apple Foundation Models execution (Apple hardware
  required; stubs tested instead).
- Hostile-code containment (the local sandbox is not a hostile-code
  boundary — see SANDBOX_SECURITY.md).
