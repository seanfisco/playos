# PlayOS Known Limitations — Genesis 1.0.0

Honest limits of this build. Nothing here is presented as more than
it is.

## 1. Local restricted sandbox, not Docker, not hostile-code isolation

Docker is unavailable on this VM, so the live runtime is a local
restricted sandbox (subprocess + POSIX rlimits + scrubbed
environment + static source scan). It is NOT a container, has no
namespace/seccomp/cgroup isolation, and is NOT a safe place for
untrusted or adversarial code. See `SANDBOX_SECURITY.md` for the
full threat model. The Docker backend is defined but raises
`RuntimeUnavailable`; implementing it requires a host with Docker.

## 2. Network isolation is by policy, not by namespace

Network is disabled by scrubbing the environment and rejecting
network imports in scanned Python source. A pre-compiled binary or
a non-Python program could still open a socket. True network
isolation needs a network namespace (Docker).

## 3. Read-only source bits do not bind for root

`src/` is set to 0o555 / files to 0o444. When the service runs as
root (as in this VM's test environment), root bypasses permission
bits, so the runtime write attempt is only enforced for non-root
users. The test suite verifies the bits themselves. Running PlayOS
as a dedicated non-root user (or under Docker) is required for the
read-only guarantee to bind.

## 4. SAIL and Synapse are UNINTEGRATED

Both adapters are explicit stubs failing closed. Consequences:
network access can never be enabled; there is no SAIL decision or
lease verification; no event is recorded in Synapse Ledger. Evidence
is held in the local hash-chained audit log and exposed via
`/evidence` for later recording once the Phase 2 integration is
approved and tested. The local log is a copy, never the shared record.

## 5. No authentication in Genesis

The API is local-only (binds 127.0.0.1 by default) and has no auth.
Per-service API keys are a Phase 2 concern. Do not expose the
Genesis service on a network interface.

## 6. Apple providers are stubs; mobile profile is simulated

Foundation Models, Core ML, Vision, and Speech providers return
`available() == False` on this Linux VM — no Apple hardware, no
Xcode. On-device validation is outstanding until Apple hardware
runs them; nothing in this build claims it. The `mobile` profile
applies iOS-class resource constraints but does not execute iOS code.

## 7. Simulation faults are preconditions, not real infrastructure failures

Faults are injected as environment variables and fixture changes
that a workload must observe through the documented `PLAYOS_FAULT*`
variables. A workload that ignores a fault passes under it. The
simulation proves the workload's *handling* of a declared fault,
not the behaviour of real infrastructure failing.

## 8. Rollback restores file contents only

Rollback restores the sandbox `src/` and `work/` trees from the
checkpoint's file copies and verifies hashes. It does not restore
external state (databases outside the sandbox, running processes,
network state) — there is none in Genesis, but a future integration
must not assume a rollback is a full system restore.

## 9. RLIMIT_AS counts virtual memory

The memory limit is enforced via `RLIMIT_AS`, which counts virtual
address space, not resident memory. A workload with a large virtual
footprint (e.g. some runtimes' reservations) can hit the limit
without using that much RAM. The 128 MB exhaustion test was verified
empirically on this VM.

## 10. No host-credential protection beyond env scrubbing

Credentials in files readable by the OS user running PlayOS are not
protected by the sandbox. Secrets must never be placed in sandbox
source, environment, or snapshots.
