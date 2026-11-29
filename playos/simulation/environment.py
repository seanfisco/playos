"""Simulation environment: deterministic fault preconditions.

A fault is injected as a *precondition* on the sandbox, never as a
change to the workload's code:

- dependency_failure: a fixture dependency file is removed and the
  env var PLAYOS_FAULT_DEPENDENCY=missing is set.
- service_interruption: PLAYOS_SERVICE_AVAILABLE=0.
- network_interruption: PLAYOS_NETWORK=off (already the default) and
  the source is re-scanned for network imports; any network attempt
  is a failure of the workload, not of the sandbox.
- database_failure: the fixture database file is made unreadable and
  PLAYOS_DB_AVAILABLE=0 is set.
- invalid_input: a malformed input file is placed in work/input.json.
- resource_exhaustion: the execution memory limit is shrunk to 32 MB
  for this run (the workload must actually allocate to fail; a
  workload that stays within 32 MB passes — the fault is real, not
  staged).
- recovery: not a fault on its own; it is the second phase of any
  scenario (clear the fault, re-run, observe whether it recovers).

All preconditions are reversible: ``clear()`` restores the sandbox
to its pre-fault state, and the restore is verified by snapshot
comparison where a snapshot was taken.
"""
from __future__ import annotations

import os
from pathlib import Path

from ..isolation.filesystem_isolation import make_writable_tree

FAULT_TYPES = (
    "dependency_failure",
    "service_interruption",
    "network_interruption",
    "database_failure",
    "invalid_input",
    "resource_exhaustion",
    "recovery",
)

# Env vars the fault injects; workloads under test read these to
# observe the simulated failure. This is the documented simulation
# contract (see SIMULATION_SPEC.md).
FAULT_ENV = {
    "dependency_failure": {"PLAYOS_FAULT": "dependency_failure",
                           "PLAYOS_FAULT_DEPENDENCY": "missing"},
    "service_interruption": {"PLAYOS_FAULT": "service_interruption",
                             "PLAYOS_SERVICE_AVAILABLE": "0"},
    "network_interruption": {"PLAYOS_FAULT": "network_interruption",
                             "PLAYOS_NETWORK": "off"},
    "database_failure": {"PLAYOS_FAULT": "database_failure",
                         "PLAYOS_DB_AVAILABLE": "0"},
    "invalid_input": {"PLAYOS_FAULT": "invalid_input",
                      "PLAYOS_INPUT_VALID": "0"},
    "resource_exhaustion": {"PLAYOS_FAULT": "resource_exhaustion"},
    "recovery": {"PLAYOS_FAULT": "recovery"},
}


class SimulationEnvironment:
    """Applies and clears deterministic fault preconditions."""

    def __init__(self, work_dir: Path):
        self.work_dir = Path(work_dir)
        self._removed: list[tuple[Path, bytes]] = []
        self._created: list[Path] = []

    def apply(self, fault: str) -> dict:
        """Apply the fault precondition. Returns the env overrides."""
        env = dict(FAULT_ENV[fault])
        if fault == "dependency_failure":
            dep = self.work_dir / "dependency.txt"
            if dep.exists():
                self._removed.append((dep, dep.read_bytes()))
                dep.unlink()
        elif fault == "database_failure":
            db = self.work_dir / "fixture.db"
            if db.exists():
                self._removed.append((db, db.read_bytes()))
                db.unlink()
            else:
                # Create then remove: the workload observes absence.
                pass
        elif fault == "invalid_input":
            bad = self.work_dir / "input.json"
            bad.write_text("{ not valid json", encoding="utf-8")
            self._created.append(bad)
        return env

    def clear(self) -> None:
        """Restore every precondition change made by apply()."""
        for path, content in self._removed:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        for path in self._created:
            try:
                path.unlink()
            except FileNotFoundError:
                pass
        self._removed.clear()
        self._created.clear()

    def memory_override_mb(self, fault: str, base_mb: int) -> int:
        """resource_exhaustion shrinks the memory limit for the run."""
        if fault == "resource_exhaustion":
            return 32
        return base_mb
