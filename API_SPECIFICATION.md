# PlayOS API Specification — v1.0.0

Base URL: `http://127.0.0.1:8008` (local-only by default).
All responses are JSON. Errors use the single error envelope from
`INTEGRATION_CONTRACT.md` §6:

```json
{
  "envelope_version": "1.0",
  "kind": "ERROR",
  "error": {
    "code": "GOVERNANCE_DENIED",
    "message": "human-readable, no secrets",
    "retryable": false,
    "correlation_id": "UUID",
    "detail": {}
  }
}
```

## Health and version

### `GET /health`
Status, version, `alir_version: "1.0"`, runtime
(`local-restricted`), `docker_available`, SAIL/Synapse integration
status (`UNINTEGRATED` in Genesis), ALIR provider availability,
`offline: true`.

### `GET /api/v1/version`
`service`, `version: "1.0.0"`, `alir_version: "1.0"`,
`contract_version: "1.0"`, `runtime`, `docker_available`.

### `GET /api/v1/alir/availability`
Per-provider availability with reasons (`AVAILABLE`,
`UNAVAILABLE_NO_HARDWARE`, `ERROR`).

## Sandboxes

### `POST /api/v1/sandboxes` — 201
Create a sandbox.

```json
{
  "name": "ralph-build-123",
  "profile": "host",
  "scope": "test:ralph-build-123",
  "command": ["python", "main.py"],
  "entrypoint": "main.py",
  "cpu_seconds": 60,
  "memory_mb": 256,
  "disk_mb": 256,
  "timeout_seconds": 30,
  "network_enabled": false,
  "source_files": {"main.py": "print('hi')"}
}
```

- `profile`: `host` (default) or `mobile`. Caps: host 1024 MB /
  120 s CPU; mobile 256 MB / 30 s CPU; disk 512 MB; timeout 300 s.
  Exceeding a cap → `VALIDATION_FAILED` (422).
- `scope` is required: every execution has a declared scope.
- `network_enabled: true` is privileged and requires SAIL
  authorization → `GOVERNANCE_DENIED` (403) in Genesis.
- `source_files` are written read-only under `src/`; relative
  paths only (escape → `VALIDATION_FAILED`).

### `GET /api/v1/sandboxes`
List all sandboxes (including destroyed ones; their records and
audit history are retained).

### `GET /api/v1/sandboxes/{id}`
One sandbox, or `NOT_FOUND` (404).

### `POST /api/v1/sandboxes/{id}/execute`
Run a command inside the sandbox.

```json
{"command": ["python", "-m", "pytest", "-q"], "entrypoint": "main.py",
 "timeout_seconds": 60, "actor_id": "agent:muse"}
```

`command` (argv list, no shell) or `entrypoint` (a file under
`src/`) or the sandbox default command. Source is scanned before
execution; network imports while network is disabled, or banned
execution primitives, → `VALIDATION_FAILED` (422). Returns
`execution_id`, `returncode`, `timed_out`, `stdout`, `stderr`,
`duration_ms`, `audit_event_id`.

### `POST /api/v1/sandboxes/{id}/simulate`
Run a command under an approved fault scenario.

```json
{"scenario": {"fault": "dependency_failure", "approved": true,
              "approved_by": "human:sean", "target": "sandbox",
              "scope": "test:ralph-build-123", "recovery": true},
 "entrypoint": "main.py"}
```

Faults: `dependency_failure`, `service_interruption`,
`network_interruption`, `database_failure`, `invalid_input`,
`resource_exhaustion`, `recovery`. Unapproved scenario, non-sandbox
target, or scope mismatch → `GOVERNANCE_DENIED` (403) /
`VALIDATION_FAILED` (422). Returns `simulation_id`, `status`
(`SIMULATED_PASSED` / `SIMULATED_FAILED` / `RECOVERED` /
`NOT_RECOVERED`), `steps`, `recovery_status`, `audit_event_id`.

### `POST /api/v1/sandboxes/{id}/snapshot` — 201
Capture a snapshot: `{"label": "before-migration", "kind":
"snapshot" | "checkpoint"}`. Returns `snapshot_id`, `manifest`
(SHA-256 per file under `src/` and `work/`), `env_config`,
`params`, `audit_event_id`.

### `POST /api/v1/sandboxes/{id}/destroy`
Remove the work tree. The sandbox record and its audit history are
retained. Destroying a destroyed sandbox → `CONFLICT` (409).
Executing in a destroyed sandbox → `CONFLICT` (409).

### `GET /api/v1/sandboxes/{id}/report`
Sandbox record, executions, simulations, snapshots, audit entries,
`audit_chain_valid`, and optional ALIR analysis (deterministic
provider only, labelled `INFERRED`; `null` when ALIR is
unavailable — the report still returns).

### `GET /api/v1/sandboxes/{id}/evidence`
Audit records shaped as Synapse events, ready for later recording.
`synapse_recorded: false` for every record in Genesis.
