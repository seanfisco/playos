"""PlayOS API — Genesis 1.0.0.

FastAPI app. Local-only by default (binds 127.0.0.1). No auth in
Genesis: the service is local-only and every privileged operation
fails closed through the UNINTEGRATED SAIL adapter. Authentication
and per-service API keys are a Phase 2 concern (see
KNOWN_LIMITATIONS.md).

Endpoints:
- GET /health, GET /api/v1/version
- POST /api/v1/sandboxes, GET /api/v1/sandboxes
- POST /api/v1/sandboxes/{id}/execute
- POST /api/v1/sandboxes/{id}/simulate
- POST /api/v1/sandboxes/{id}/snapshot
- POST /api/v1/sandboxes/{id}/destroy
- GET /api/v1/sandboxes/{id}/report
- GET /api/v1/sandboxes/{id}/evidence  (evidence package for Synapse)
- GET /api/v1/alir/availability

ALIR is used only for optional, labelled analysis in /report. It is
never on the critical path of a deterministic operation.
"""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from . import __alir_version__, __version__
from .audit import AuditLog
from .errors import PlayOSError, error_envelope
from .governance.sail_adapter import SailAdapter
from .integrations.alir_client import ALIRClient, ALIRRequest
from .ledger.synapse_adapter import SynapseAdapter
from .models import (
    ExecuteOut, ExecuteRequest, ReportOut, SandboxCreate, SandboxOut,
    SimulateOut, SimulateRequest, SnapshotOut, SnapshotRequest)
from .recovery.checkpoint import CheckpointManager
from .recovery.rollback_simulator import RollbackSimulator
from .runtime.container_runtime import detect_docker
from .runtime.execution_controller import ExecutionController
from .runtime.sandbox_manager import SandboxManager
from .simulation.scenario_engine import ScenarioEngine
from .simulation.state_snapshot import SnapshotManager
from .store import Store
from .testing.regression_runner import RegressionRunner
from .testing.security_runner import SecurityRunner
from .testing.test_executor import TestExecutor

BASE_DIR = Path(__file__).resolve().parent.parent


def _env_path(name: str, default: str) -> Path:
    return Path(os.environ.get(name, default))


class PlayOSApp:
    """Holds the wired-together services for one app instance."""

    def __init__(self, db_path: Path | None = None,
                 sandbox_root: Path | None = None,
                 snapshot_dir: Path | None = None):
        self.db_path = db_path or _env_path("PLAYOS_DB_PATH",
                                            str(BASE_DIR / "playos.db"))
        self.sandbox_root = sandbox_root or _env_path(
            "PLAYOS_SANDBOX_ROOT", str(BASE_DIR / "sandboxes"))
        self.snapshot_dir = snapshot_dir or _env_path(
            "PLAYOS_SNAPSHOT_DIR", str(BASE_DIR / "snapshots"))
        self.store = Store(self.db_path)
        self.audit = AuditLog(self.store)
        self.sail = SailAdapter()
        self.synapse = SynapseAdapter(self.store)
        self.alir = ALIRClient(audit=self.audit)
        self.sandboxes = SandboxManager(self.store, self.audit,
                                        self.sandbox_root, self.sail)
        self.executor = ExecutionController(self.store, self.audit,
                                           self.sandbox_root)
        self.scenarios = ScenarioEngine(self.store, self.audit,
                                        self.executor, self.sandboxes,
                                        self.sail)
        self.snapshots = SnapshotManager(self.store, self.audit,
                                         self.sandbox_root, self.snapshot_dir)
        self.checkpoints = CheckpointManager(self.snapshots)
        self.rollback = RollbackSimulator(self.store, self.audit,
                                          self.snapshots, self.sandbox_root)
        self.test_executor = TestExecutor(self.executor)
        self.regression = RegressionRunner(self.test_executor)
        self.security = SecurityRunner(self.sandbox_root)


def create_app(db_path: Path | None = None,
               sandbox_root: Path | None = None,
               snapshot_dir: Path | None = None) -> FastAPI:
    services = PlayOSApp(db_path, sandbox_root, snapshot_dir)
    app = FastAPI(title="PlayOS", version=__version__)
    app.state.services = services

    @app.exception_handler(PlayOSError)
    async def playos_error_handler(request: Request, exc: PlayOSError):
        return JSONResponse(status_code=exc.status,
                            content=error_envelope(exc))

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request,
                                       exc: RequestValidationError):
        err = PlayOSError("VALIDATION_FAILED",
                          "request validation failed",
                          detail={"errors": exc.errors()})
        return JSONResponse(status_code=err.status,
                            content=error_envelope(err))

    @app.get("/health")
    def health():
        return {
            "status": "ok",
            "service": "playos",
            "version": __version__,
            "alir_version": __alir_version__,
            "runtime": "local-restricted",
            "docker_available": detect_docker(),
            "sail": services.sail.integration_status()["status"],
            "synapse": services.synapse.integration_status()["status"],
            "alir": services.alir.availability(),
            "offline": True,
        }

    @app.get("/api/v1/version")
    def version():
        return {"service": "playos", "version": __version__,
                "alir_version": __alir_version__,
                "contract_version": "1.0",
                "runtime": "local-restricted",
                "docker_available": detect_docker()}

    @app.get("/api/v1/alir/availability")
    def alir_availability():
        return {"providers": services.alir.availability()}

    @app.post("/api/v1/sandboxes", response_model=SandboxOut, status_code=201)
    def create_sandbox(body: SandboxCreate):
        return services.sandboxes.create(body.model_dump())

    @app.get("/api/v1/sandboxes", response_model=list[SandboxOut])
    def list_sandboxes():
        return services.sandboxes.list()

    @app.get("/api/v1/sandboxes/{sandbox_id}", response_model=SandboxOut)
    def get_sandbox(sandbox_id: str):
        return services.sandboxes.get(sandbox_id)

    @app.post("/api/v1/sandboxes/{sandbox_id}/execute",
              response_model=ExecuteOut)
    def execute(sandbox_id: str, body: ExecuteRequest):
        sandbox = services.sandboxes.get(sandbox_id)
        return services.executor.execute(
            sandbox, command=body.command, entrypoint=body.entrypoint,
            timeout_seconds=body.timeout_seconds, actor_id=body.actor_id)

    @app.post("/api/v1/sandboxes/{sandbox_id}/simulate",
              response_model=SimulateOut)
    def simulate(sandbox_id: str, body: SimulateRequest):
        sandbox = services.sandboxes.get(sandbox_id)
        return services.scenarios.run_simulation(
            sandbox, body.scenario.model_dump(),
            command=body.command, entrypoint=body.entrypoint,
            actor_id=body.actor_id)

    @app.post("/api/v1/sandboxes/{sandbox_id}/snapshot",
              response_model=SnapshotOut, status_code=201)
    def snapshot(sandbox_id: str, body: SnapshotRequest):
        sandbox = services.sandboxes.get(sandbox_id)
        return services.snapshots.create_snapshot(
            sandbox, body.label, kind=body.kind, actor_id=body.actor_id)

    @app.post("/api/v1/sandboxes/{sandbox_id}/destroy",
              response_model=SandboxOut)
    def destroy(sandbox_id: str):
        return services.sandboxes.destroy(sandbox_id)

    @app.get("/api/v1/sandboxes/{sandbox_id}/report",
              response_model=ReportOut)
    def report(sandbox_id: str):
        sandbox = services.sandboxes.get(sandbox_id)
        executions = services.store.list_executions(sandbox_id)
        simulations = services.store.list_simulations(sandbox_id)
        snapshots = services.store.list_snapshots(sandbox_id)
        audit = services.store.list_audit(sandbox_id)
        chain = services.audit.verify_chain()
        # Optional, labelled ALIR analysis. Deterministic provider only;
        # never on the critical path: if it is unavailable the report
        # still returns, with analysis=null.
        analysis = None
        if executions:
            latest = executions[-1]
            response = services.alir.generate(ALIRRequest(
                provider_id="deterministic",
                task="classify-execution",
                input={"returncode": latest.get("returncode"),
                       "timed_out": bool(latest.get("timed_out")),
                       "stderr": latest.get("stderr", "")}),
                subject_id=sandbox_id)
            if response.status == "OK":
                analysis = {"provider": response.provider_id,
                            "task": "classify-execution",
                            "output": response.output,
                            "label": "INFERRED"}
        return {
            "sandbox": sandbox,
            "executions": executions,
            "simulations": simulations,
            "snapshots": snapshots,
            "audit": audit,
            "audit_chain_valid": chain["valid"],
            "analysis": analysis,
        }

    @app.get("/api/v1/sandboxes/{sandbox_id}/evidence")
    def evidence(sandbox_id: str):
        services.sandboxes.get(sandbox_id)
        return services.synapse.evidence_package(sandbox_id)

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("playos.main:app",
                host=os.environ.get("PLAYOS_HOST", "127.0.0.1"),
                port=int(os.environ.get("PLAYOS_PORT", "8008")))
