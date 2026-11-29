"""Resource limits for the local restricted sandbox.

Limits are validated against hard caps at sandbox creation and
enforced in the child process before exec via POSIX ``resource``
rlimits (RLIMIT_AS for memory, RLIMIT_CPU for CPU time, RLIMIT_FSIZE
for per-file disk writes, RLIMIT_NPROC for process count). Wall-clock
timeout is enforced separately by the execution controller.

Caps (Genesis): memory <= 1024 MB, CPU <= 120 s, disk <= 512 MB,
timeout <= 300 s. The mobile profile halves the memory and CPU caps
to simulate iOS-class constraints (see ARCHITECTURE.md).
"""
from __future__ import annotations

from dataclasses import dataclass

from ..errors import PlayOSError

MAX_MEMORY_MB = 1024
MAX_CPU_SECONDS = 120
MAX_DISK_MB = 512
MAX_TIMEOUT_SECONDS = 300
MAX_PROCESSES = 32

MOBILE_MAX_MEMORY_MB = 256
MOBILE_MAX_CPU_SECONDS = 30


@dataclass(frozen=True)
class ResourceLimits:
    cpu_seconds: int
    memory_mb: int
    disk_mb: int
    timeout_seconds: int
    max_processes: int = MAX_PROCESSES


def validate_limits(profile: str, cpu_seconds: int, memory_mb: int,
                    disk_mb: int, timeout_seconds: int) -> ResourceLimits:
    """Validate requested limits against the profile caps.

    Raises PlayOSError VALIDATION_FAILED when a request exceeds a cap.
    """
    mem_cap = MOBILE_MAX_MEMORY_MB if profile == "mobile" else MAX_MEMORY_MB
    cpu_cap = MOBILE_MAX_CPU_SECONDS if profile == "mobile" else MAX_CPU_SECONDS
    if memory_mb > mem_cap:
        raise PlayOSError(
            "VALIDATION_FAILED",
            f"memory_mb {memory_mb} exceeds {profile} cap {mem_cap}")
    if cpu_seconds > cpu_cap:
        raise PlayOSError(
            "VALIDATION_FAILED",
            f"cpu_seconds {cpu_seconds} exceeds {profile} cap {cpu_cap}")
    if disk_mb > MAX_DISK_MB:
        raise PlayOSError(
            "VALIDATION_FAILED",
            f"disk_mb {disk_mb} exceeds cap {MAX_DISK_MB}")
    if timeout_seconds > MAX_TIMEOUT_SECONDS:
        raise PlayOSError(
            "VALIDATION_FAILED",
            f"timeout_seconds {timeout_seconds} exceeds cap {MAX_TIMEOUT_SECONDS}")
    if cpu_seconds < 1 or memory_mb < 1 or disk_mb < 1 or timeout_seconds < 1:
        raise PlayOSError("VALIDATION_FAILED", "limits must be positive")
    return ResourceLimits(cpu_seconds=cpu_seconds, memory_mb=memory_mb,
                          disk_mb=disk_mb, timeout_seconds=timeout_seconds)


def build_preexec_fn(limits: ResourceLimits):
    """Return a preexec_fn applying rlimits in the child, or None."""
    try:
        import resource

        mem_bytes = limits.memory_mb * 1024 * 1024
        disk_bytes = limits.disk_mb * 1024 * 1024

        def preexec():
            resource.setrlimit(resource.RLIMIT_AS,
                               (mem_bytes, mem_bytes))
            resource.setrlimit(resource.RLIMIT_CPU,
                               (limits.cpu_seconds, limits.cpu_seconds))
            resource.setrlimit(resource.RLIMIT_FSIZE,
                               (disk_bytes, disk_bytes))
            resource.setrlimit(resource.RLIMIT_NPROC,
                               (limits.max_processes, limits.max_processes))
        return preexec
    except Exception:
        return None
