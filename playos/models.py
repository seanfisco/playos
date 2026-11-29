"""Pydantic request/response models for the PlayOS API (v1.0.0)."""
from __future__ import annotations

from pydantic import BaseModel, Field


class SandboxCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    profile: str = Field("host", pattern="^(host|mobile)$")
    scope: str = Field(..., min_length=1, max_length=256,
                       description="Declared execution scope; every execution has one.")
    command: list[str] | None = Field(
        None, description="Default command (argv tokens, no shell) run by /execute when no command is given.")
    entrypoint: str | None = Field(
        None, description="Source file inside the sandbox src/ tree to run, e.g. 'main.py'.")
    cpu_seconds: int = Field(60, ge=1, le=120)
    memory_mb: int = Field(256, ge=16, le=1024)
    disk_mb: int = Field(256, ge=16, le=512)
    timeout_seconds: int = Field(30, ge=1, le=300)
    network_enabled: bool = Field(
        False, description="Privileged: enabling requires SAIL authorization. "
                           "SAIL is UNINTEGRATED in Genesis, so true is rejected.")
    source_files: dict[str, str] | None = Field(
        None, description="Files written read-only under src/, relative paths only.")


class SandboxOut(BaseModel):
    sandbox_id: str
    name: str
    profile: str
    scope: str
    status: str
    cpu_seconds: int
    memory_mb: int
    disk_mb: int
    timeout_seconds: int
    network_enabled: bool
    runtime: str
    command: list[str] | None
    source_hash: str | None
    created_at: str
    updated_at: str


class ExecuteRequest(BaseModel):
    command: list[str] | None = None
    entrypoint: str | None = None
    timeout_seconds: int | None = Field(None, ge=1, le=300)
    actor_id: str = "agent:muse"


class ExecuteOut(BaseModel):
    execution_id: str
    sandbox_id: str
    command: list[str]
    returncode: int | None
    timed_out: bool
    stdout: str
    stderr: str
    duration_ms: int
    fault: str | None
    audit_event_id: str | None


class FaultScenario(BaseModel):
    fault: str = Field(..., pattern="^(dependency_failure|service_interruption|network_interruption|database_failure|invalid_input|resource_exhaustion|recovery)$")
    approved: bool = Field(False, description="Explicit approval for this scenario is required.")
    approved_by: str = Field("", description="Principal that approved the scenario.")
    target: str = Field("sandbox", description="Fault injection target. Only 'sandbox' is permitted.")
    scope: str = Field("", description="Must match the sandbox scope.")
    recovery: bool = Field(False, description="If true, re-run after clearing the fault and report recovery.")


class SimulateRequest(BaseModel):
    scenario: FaultScenario
    command: list[str] | None = None
    entrypoint: str | None = None
    actor_id: str = "agent:muse"


class SimulateOut(BaseModel):
    simulation_id: str
    sandbox_id: str
    fault: str
    status: str
    steps: list[dict]
    recovery_attempted: bool
    recovery_status: str | None
    audit_event_id: str | None


class SnapshotRequest(BaseModel):
    label: str = Field(..., min_length=1, max_length=128)
    kind: str = Field("snapshot", pattern="^(snapshot|checkpoint)$")
    actor_id: str = "agent:muse"


class SnapshotOut(BaseModel):
    snapshot_id: str
    sandbox_id: str
    label: str
    kind: str
    manifest: dict
    env_config: dict
    params: dict
    created_at: str
    audit_event_id: str | None


class ReportOut(BaseModel):
    sandbox: dict
    executions: list[dict]
    simulations: list[dict]
    snapshots: list[dict]
    audit: list[dict]
    audit_chain_valid: bool
    analysis: dict | None
