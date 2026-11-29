"""Container runtime abstraction.

Docker is the INTENDED runtime for PlayOS, but it is unavailable on
this VM. The interface is defined here so a Docker backend can be
added without changing callers; the live backend in Genesis is the
local restricted sandbox (subprocess + rlimits + scrubbed env +
read-only source). ``runtime`` is always recorded on the sandbox so
no run can be mistaken for a Docker run.

``DockerRuntime`` exists as an explicit unavailable backend: it
reports why it cannot run here instead of silently falling back.
"""
from __future__ import annotations

import shutil
from pathlib import Path

from ..errors import PlayOSError
from ..isolation.network_policy import clean_env
from ..isolation.process_isolation import ProcessResult, run_isolated
from ..runtime.resource_limiter import ResourceLimits


class RuntimeUnavailable(PlayOSError):
    def __init__(self, message: str):
        super().__init__("SERVICE_UNAVAILABLE", message)


class ContainerRuntime:
    """Interface every execution backend implements."""

    runtime_id: str = "base"

    def available(self) -> bool:
        raise NotImplementedError

    def run(self, command: list[str], cwd: Path, env: dict,
            limits: ResourceLimits, timeout_seconds: int) -> ProcessResult:
        raise NotImplementedError


class LocalRestrictedRuntime(ContainerRuntime):
    """Local restricted sandbox. NOT Docker, NOT hostile-code isolation.

    See SANDBOX_SECURITY.md for the threat model.
    """

    runtime_id = "local-restricted"

    def available(self) -> bool:
        return True

    def run(self, command, cwd, env, limits, timeout_seconds):
        return run_isolated(command, cwd, clean_env(env),
                            limits, timeout_seconds)


class DockerRuntime(ContainerRuntime):
    """Intended production runtime. Unavailable on this host."""

    runtime_id = "docker"

    def available(self) -> bool:
        return shutil.which("docker") is not None

    def run(self, command, cwd, env, limits, timeout_seconds):
        if not self.available():
            raise RuntimeUnavailable(
                "Docker is not available on this host; the local "
                "restricted runtime is used instead. This run was not "
                "executed in a Docker container.")
        raise RuntimeUnavailable(
            "Docker backend is defined but not implemented in Genesis 1.0.0; "
            "use the local restricted runtime.")


def detect_docker() -> bool:
    return shutil.which("docker") is not None


def default_runtime() -> ContainerRuntime:
    return LocalRestrictedRuntime()
