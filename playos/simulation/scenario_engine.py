"""Scenario engine: run a workload under a fault, observe, recover.

Deterministic outcome semantics (see SIMULATION_SPEC.md):

- SIMULATED_PASSED: the workload exited 0 under the fault — it
  handled the failure (or the fault did not affect it).
- SIMULATED_FAILED: the workload exited non-zero / timed out under
  the fault, and no recovery was requested.
- RECOVERED: the workload failed under the fault, then exited 0 after
  the fault was cleared (recovery re-run). The failure and the
  recovery are both recorded as steps.
- NOT_RECOVERED: the workload still failed after the fault was cleared.

Each step (snapshot, inject, execute, clear, re-execute) is recorded
in the simulation record and in the audit log. A simulation never
changes anything outside its own sandbox.
"""
from __future__ import annotations

import uuid

from ..audit import utc_now
from ..errors import PlayOSError
from .environment import SimulationEnvironment
from .fault_injection import FaultInjector


class ScenarioEngine:
    def __init__(self, store, audit, executor, sandbox_manager,
                 sail_adapter):
        self.store = store
        self.audit = audit
        self.executor = executor
        self.sandbox_manager = sandbox_manager
        self.injector = FaultInjector(store, audit, sail_adapter)

    def run_simulation(self, sandbox: dict, scenario: dict,
                       command=None, entrypoint=None,
                       actor_id: str = "agent:muse") -> dict:
        if sandbox["status"] == "DESTROYED":
            raise PlayOSError("CONFLICT", "sandbox is destroyed")
        approved = self.injector.validate_scenario(sandbox, scenario)
        fault = scenario["fault"]
        recovery = bool(scenario.get("recovery", False))
        work_dir = self.sandbox_manager.work_dir(sandbox["sandbox_id"])
        env = SimulationEnvironment(work_dir)
        steps: list[dict] = []

        # Step 1: apply the fault precondition.
        fault_env = env.apply(fault)
        self.injector.record_injection(sandbox["sandbox_id"], fault, actor_id)
        steps.append({"step": "inject_fault", "fault": fault,
                      "env": sorted(fault_env.keys())})

        # Step 2: run the workload under the fault.
        mem_mb = env.memory_override_mb(fault, sandbox["memory_mb"])
        faulted_sandbox = dict(sandbox)
        faulted_sandbox["memory_mb"] = mem_mb
        run = self.executor.execute(
            faulted_sandbox, command=command, entrypoint=entrypoint,
            fault=fault, env_extra=fault_env, actor_id=actor_id)
        steps.append({"step": "execute_under_fault", "fault": fault,
                      "execution_id": run["execution_id"],
                      "returncode": run["returncode"],
                      "timed_out": run["timed_out"]})
        faulted_ok = run["returncode"] == 0 and not run["timed_out"]

        # Step 3: optional recovery — clear the fault and re-run, but only
        # if the faulted run actually failed. A workload that passed
        # under the fault needs no recovery.
        recovery_status = None
        if recovery and not faulted_ok:
            env.clear()
            self.injector.record_clear(sandbox["sandbox_id"], fault, actor_id)
            steps.append({"step": "clear_fault", "fault": fault})
            rerun = self.executor.execute(
                sandbox, command=command, entrypoint=entrypoint,
                fault=None, actor_id=actor_id)
            steps.append({"step": "execute_after_recovery",
                          "execution_id": rerun["execution_id"],
                          "returncode": rerun["returncode"],
                          "timed_out": rerun["timed_out"]})
            recovered_ok = rerun["returncode"] == 0 and not rerun["timed_out"]
            recovery_status = "RECOVERED" if recovered_ok else "NOT_RECOVERED"
        else:
            env.clear()
            self.injector.record_clear(sandbox["sandbox_id"], fault, actor_id)
            if recovery:
                recovery_status = "NOT_NEEDED"

        if recovery and not faulted_ok:
            status = recovery_status
        else:
            status = "SIMULATED_PASSED" if faulted_ok else "SIMULATED_FAILED"

        simulation_id = str(uuid.uuid4())
        audit_rec = self.audit.append(
            "SIMULATION_COMPLETED", actor_id=actor_id,
            subject_id=sandbox["sandbox_id"],
            evidence_reference=simulation_id,
            payload={"simulation_id": simulation_id, "fault": fault,
                     "status": status, "scenario_id": approved["scenario_id"],
                     "steps": steps, "recovery_status": recovery_status})
        self.store.insert_simulation({
            "simulation_id": simulation_id,
            "sandbox_id": sandbox["sandbox_id"],
            "scenario": scenario,
            "fault": fault,
            "status": status,
            "steps": steps,
            "recovery_attempted": recovery,
            "recovery_status": recovery_status,
            "created_at": utc_now(),
            "audit_event_id": audit_rec["event_id"],
        })
        return {
            "simulation_id": simulation_id,
            "sandbox_id": sandbox["sandbox_id"],
            "fault": fault,
            "status": status,
            "steps": steps,
            "recovery_attempted": recovery,
            "recovery_status": recovery_status,
            "audit_event_id": audit_rec["event_id"],
        }
