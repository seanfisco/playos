# PlayOS Sandbox Security — Threat Model (Genesis 1.0.0)

## What the Genesis sandbox IS

A **local restricted sandbox**: a subprocess running with

- its own working directory under the sandbox root (`src/` read-only,
  `work/` writable),
- a scrubbed environment (credential-like variables and proxies
  removed, minimal `PATH`, `HOME` set to the work dir),
- POSIX rlimits: `RLIMIT_AS` (memory), `RLIMIT_CPU` (CPU time),
  `RLIMIT_FSIZE` (per-file disk writes), `RLIMIT_NPROC` (process
  count),
- a wall-clock timeout that kills the whole process group,
- static source scanning before execution (network imports rejected
  while network is disabled; `os.system` / `os.popen` / `subprocess`
  rejected always),
- stdout/stderr captured, never streamed to the host terminal,
- network disabled by default (no proxy variables, no network
  imports allowed in scanned source).

## What the Genesis sandbox IS NOT

- **Not Docker.** Docker is the intended runtime and is unavailable
  on this VM. `DockerRuntime` exists as an explicit unavailable
  backend. The `runtime` field on every sandbox record is
  `"local-restricted"`, so no run can be mistaken for a Docker run.
- **Not complete hostile-code isolation.** There is no namespace,
  seccomp, or cgroup isolation here. A hostile process that escapes
  the Python-level restrictions is not contained by a namespace.
  Do not run untrusted or adversarial code in the Genesis sandbox.
- **Not a network namespace.** Network is disabled by policy
  (scrubbed environment + static scan), not by a network namespace.
  A workload that finds another way to reach the network (e.g. a
  pre-compiled binary, or a non-Python program) is not blocked by
  the Genesis sandbox. True network isolation requires Docker.
- **Not a privilege boundary against root.** The sandbox runs as the
  same OS user as the PlayOS process. Read-only bits (0o444/0o555)
  do not bind for root. On this VM the service runs as root in the
  test environment, so the read-only test verifies the permission
  bits themselves; the runtime write attempt is only enforced for
  non-root users.

## Threat model (Genesis)

| Threat | Mitigation in Genesis | Residual risk |
|---|---|---|
| Workload reads host files | cwd confined to sandbox; source scan rejects absolute host paths in Python source; env scrubbed | A non-Python binary or `..` traversal in an unscanned file type can still read host files the OS user can read |
| Workload writes outside sandbox | `src/` read-only; paths resolved with `resolve_within` and rejected on escape | Same as above for non-Python code; no mount namespace |
| Workload exfiltrates data over network | Network imports rejected; proxies/credentials stripped; network off by default | No network namespace; a binary could open a socket |
| Workload exhausts host resources | RLIMIT_AS/CPU/FSIZE/NPROC + wall-clock timeout + process-group kill | RLIMIT_AS counts virtual memory; a fork bomb is bounded by RLIMIT_NPROC but the limit is per-user, not per-sandbox, on some kernels |
| Workload steals host credentials | Credential-like env vars stripped | Credentials in files readable by the OS user are not protected |
| Workload persists after destroy | Process group killed on timeout; destroy removes the work tree | A daemonized grandchild that double-forks out of the process group could survive; destroy does not scan for it |
| Fault injection escapes the sandbox | Scenarios are validated: target must be `sandbox`, scope must match, approval required; injection only touches the sandbox work dir and env vars | N/A — there is no production target in PlayOS at all |

## Rules

1. Only run code that has passed the security scan (or code you
   wrote and trust) in the Genesis sandbox.
2. Never enable network in a sandbox without SAIL authorization.
   In Genesis that authorization is unavailable, so network stays off.
3. Never treat a Genesis sandbox run as proof of hostile-code safety.
4. Docker (or an equivalent container runtime with namespaces and
   seccomp) is required before running untrusted code. That upgrade
   is a documented future step, not a Genesis claim.
5. Secrets never enter a sandbox: not in source, not in env, not in
   snapshots. The security runner flags credential-like assignments
   in source as CRITICAL findings.

## Stronger isolation (future, not Genesis)

- Docker backend (`runtime/container_runtime.py::DockerRuntime`) with
  `--network none`, read-only root filesystem, `--pids-limit`,
  `--memory`, `--cpus`, seccomp profile, no capabilities.
- gVisor / Kata Containers where hostile code must be assumed.
- Per-sandbox OS user + `setuid`/`setgid` so read-only bits bind.
- A network namespace (or an egress proxy that denies by default).
