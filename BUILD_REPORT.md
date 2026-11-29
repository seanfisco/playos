# PlayOS Build Report — Genesis 1.0.0

Date: 2026-11-29. **PROJECT_ID:** PLAYOS-001. **Version:** 1.0.0.
Stack: Python 3.12+, FastAPI, SQLite. $0 spend. No network access
used. No Docker run (unavailable on this VM; `docker-compose.yml`
provided for the intended deployment shape, not executed).

## What was built

Sovereign Isolated Execution and Simulation Environment, in the
offline Apple-intelligence direction, per
`ecosystem/CONTRACTS.md` v1.0, `ecosystem/INTEGRATION_CONTRACT.md`
v1.0 (approved), `ecosystem/ALIR_SPEC.md` v1.0, and
`ecosystem/OFFLINE_FIRST_PROGRAM.md` (12 non-negotiable offline
requirements, all met — see TEST_REPORT.md).

### Modules (25 Python files)

- `playos/runtime/`: `sandbox_manager.py` (provisioning, lifecycle,
  destruction), `container_runtime.py` (runtime interface;
  `LocalRestrictedRuntime` live, `DockerRuntime` explicitly
  unavailable), `execution_controller.py` (argv-only execution,
  source scan, evidence recording), `resource_limiter.py`
  (profile caps, POSIX rlimits).
- `playos/isolation/`: `filesystem_isolation.py` (path confinement,
  read-only source, hashing), `network_policy.py` (env scrubbing,
  network-import scan, privileged network gate),
  `process_isolation.py` (process-group execution, timeout kill).
- `playos/simulation/`: `environment.py` (deterministic fault
  preconditions), `fault_injection.py` (approval-gated,
  sandbox-only), `scenario_engine.py` (simulate + recovery),
  `state_snapshot.py` (hash manifests, verify, compare, file copies).
- `playos/testing/`: `test_executor.py`, `regression_runner.py`,
  `security_runner.py` (Aegis-shaped local findings, UNKNOWN).
- `playos/recovery/`: `checkpoint.py`, `rollback_simulator.py`
  (simulate dry-run / apply, hash-verified).
- `playos/governance/sail_adapter.py`: UNINTEGRATED stub, fails closed.
- `playos/ledger/synapse_adapter.py`: UNINTEGRATED stub, fails closed;
  evidence package exposed for later recording.
- `playos/integrations/alir_client.py`: ALIR_SPEC v1.0 providers —
  `DeterministicProvider` live; Foundation Models / Core ML / Vision /
  Speech stubs (`available() == False`); availability monitor;
  inference audit (hashes only).
- `playos/audit.py` (hash-chained local audit log), `store.py`
  (SQLite), `models.py`, `main.py` (FastAPI app factory + routes),
  `errors.py` (contract §6 error envelope, including a handler that
  maps FastAPI request-validation errors onto it).

### API

`GET /health`, `GET /api/v1/version`,
`GET /api/v1/alir/availability`,
`POST /api/v1/sandboxes`, `GET /api/v1/sandboxes`,
`GET /api/v1/sandboxes/{id}`,
`POST /api/v1/sandboxes/{id}/execute`,
`POST /api/v1/sandboxes/{id}/simulate`,
`POST /api/v1/sandboxes/{id}/snapshot`,
`POST /api/v1/sandboxes/{id}/destroy`,
`GET /api/v1/sandboxes/{id}/report`,
`GET /api/v1/sandboxes/{id}/evidence`.

### Tests

47 tests, **47 passed, 0 failed** (see TEST_REPORT.md for the
breakdown). Command: `.venv/bin/python -m pytest tests/`.

### Bugs found and fixed during the build

1. `store.insert_sandbox` had 14 SQL placeholders for 15 columns
   (caught by the first full test run).
2. FastAPI's own request-validation errors bypassed the contract
   error envelope — added a `RequestValidationError` handler mapping
   them to `VALIDATION_FAILED`.
3. The fault-aware test workload could not observe
   `network_interruption` through `PLAYOS_NETWORK` (the sandbox env
   always sets it to `off`) — the documented contract now uses
   `PLAYOS_FAULT` for that fault.
4. Rollback initially had no file copies to restore from — snapshots
   now store file copies alongside the hash manifest.

## Files delivered

README.md, ARCHITECTURE.md, SANDBOX_SECURITY.md, SIMULATION_SPEC.md,
FAULT_INJECTION.md, API_SPECIFICATION.md, TEST_REPORT.md,
BUILD_REPORT.md, KNOWN_LIMITATIONS.md, requirements.txt,
docker-compose.yml (not run), .gitignore. No other project directory
was modified; the five Genesis repos and sovereign-nexus are untouched.
No persistent server is running.
