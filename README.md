# PlayOS — Sovereign Isolated Execution and Simulation Environment

**PROJECT_ID:** PLAYOS-001 · **VERSION:** 1.0.0 · **Status:** Genesis 1.0.0

PlayOS is an isolated software execution and simulation environment
for autonomous agents and software development workflows. It is a
**sandbox runtime, not a production deployment engine.**

## What it does

- Provisions isolated sandboxes with CPU, memory, disk, timeout, and
  process limits; network disabled by default; read-only source
  mounts; scrubbed environment (no host credentials, no proxies).
- Executes commands and test suites inside sandboxes and records
  deterministic results.
- Simulates failures (dependency, service, network, database, invalid
  input, resource exhaustion) under approved, sandbox-only scenarios,
  and simulates recovery.
- Captures verifiable snapshots (file hashes, environment config,
  dependency versions, parameters) and checkpoints; simulates and
  applies rollbacks with hash verification.
- Produces a hash-chained audit record for every run, simulation,
  snapshot, and fault injection — evidence that survives sandbox
  destruction and is exposed for later recording in Synapse Ledger.

## What it does NOT do

- It does **not** run Docker on this host. The Genesis runtime is a
  local restricted sandbox (subprocess + POSIX rlimits + scrubbed
  environment). Docker is the intended runtime; see
  `SANDBOX_SECURITY.md` for the honest threat model.
- It does **not** authorize anything. SAIL is the sole governance
  authority; the SAIL adapter is UNINTEGRATED in Genesis, so every
  privileged operation (network access, fault injection without an
  approved scenario) fails closed.
- It does **not** record into Synapse Ledger. The Synapse adapter is
  UNINTEGRATED; evidence is held in the local hash-chained audit log
  and exposed via `GET /api/v1/sandboxes/{id}/evidence` for later
  recording.
- It does **not** use any model to decide anything. ALIR is used
  only for optional, labelled analysis in reports
  (`DeterministicProvider` live; Apple providers are stubs returning
  unavailable). Execution, validation, hashing, and audit never call
  ALIR.

## Offline-first

PlayOS passes the 12 non-negotiable offline requirements
(`ecosystem/OFFLINE_FIRST_PROGRAM.md`): no internet, no API keys, no
remote model, no Private Cloud Compute, no telemetry, no remote
downloads during operation, no unauthorized network access, no
autonomous constitutional changes, no model-generated authorization
decisions, no privileged execution without SAIL authorization, no
loss of evidence on failure, no dependence on model availability
for deterministic operations. ALIR spec v1.0; `alir_version: "1.0"`.

## Two execution profiles

- **PlayOS Host** (default): full isolated build and execution on a
  desktop OS. Caps: 1024 MB memory, 120 s CPU, 512 MB disk, 300 s
  timeout.
- **PlayOS Mobile**: simulates iOS-class constraints — lighter
  limits (256 MB memory, 30 s CPU), lightweight execution, local
  tests, replay, model-assisted analysis. This is a *simulated*
  profile on this VM: it does not run iOS code. See `ARCHITECTURE.md`.

## Quick start

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m uvicorn playos.main:app --host 127.0.0.1 --port 8008
```

`GET /health` · `GET /api/v1/version` · full API in
`API_SPECIFICATION.md`.

## Layout

```
playos/
├── runtime/      sandbox_manager, container_runtime, execution_controller, resource_limiter
├── isolation/    filesystem_isolation, network_policy, process_isolation
├── simulation/   environment, fault_injection, scenario_engine, state_snapshot
├── testing/      test_executor, regression_runner, security_runner
├── recovery/     checkpoint, rollback_simulator
├── governance/   sail_adapter (UNINTEGRATED stub)
├── ledger/       synapse_adapter (UNINTEGRATED stub)
├── integrations/ alir_client (ALIR_SPEC v1.0 providers)
├── audit.py      hash-chained local audit log (CONTRACTS.md §5)
├── store.py      SQLite store
├── models.py     API models
└── main.py       FastAPI app
tests/            pytest suite (47 tests, all passing)
```

## Contracts

Built against `ecosystem/CONTRACTS.md` v1.0,
`ecosystem/INTEGRATION_CONTRACT.md` v1.0 (approved), and
`ecosystem/ALIR_SPEC.md` v1.0. Cross-project adapters are explicit
UNINTEGRATED stubs failing closed. PlayOS creates no ledger, no
governance engine, and no identity authority of its own.
