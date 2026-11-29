"""SQLite store for PlayOS Genesis.

Each system remains independently operable with its own SQLite store
(CONTRACTS.md section 8). Tables: sandboxes, executions, simulations,
snapshots, scenarios, audit (hash-chained, see audit.py). No network,
no external service.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS sandboxes (
    sandbox_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    profile TEXT NOT NULL,
    scope TEXT NOT NULL,
    status TEXT NOT NULL,
    cpu_seconds INTEGER NOT NULL,
    memory_mb INTEGER NOT NULL,
    disk_mb INTEGER NOT NULL,
    timeout_seconds INTEGER NOT NULL,
    network_enabled INTEGER NOT NULL,
    runtime TEXT NOT NULL,
    command TEXT,
    source_hash TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS executions (
    execution_id TEXT PRIMARY KEY,
    sandbox_id TEXT NOT NULL,
    command TEXT NOT NULL,
    returncode INTEGER,
    timed_out INTEGER NOT NULL,
    stdout TEXT NOT NULL,
    stderr TEXT NOT NULL,
    fault TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    duration_ms INTEGER NOT NULL,
    audit_event_id TEXT
);
CREATE TABLE IF NOT EXISTS simulations (
    simulation_id TEXT PRIMARY KEY,
    sandbox_id TEXT NOT NULL,
    scenario TEXT NOT NULL,
    fault TEXT NOT NULL,
    status TEXT NOT NULL,
    steps TEXT NOT NULL,
    recovery_attempted INTEGER NOT NULL,
    recovery_status TEXT,
    created_at TEXT NOT NULL,
    audit_event_id TEXT
);
CREATE TABLE IF NOT EXISTS snapshots (
    snapshot_id TEXT PRIMARY KEY,
    sandbox_id TEXT NOT NULL,
    label TEXT NOT NULL,
    kind TEXT NOT NULL,
    manifest TEXT NOT NULL,
    env_config TEXT NOT NULL,
    params TEXT NOT NULL,
    created_at TEXT NOT NULL,
    audit_event_id TEXT
);
CREATE TABLE IF NOT EXISTS scenarios (
    scenario_id TEXT PRIMARY KEY,
    sandbox_id TEXT NOT NULL,
    fault TEXT NOT NULL,
    approved INTEGER NOT NULL,
    approved_by TEXT NOT NULL,
    target TEXT NOT NULL,
    scope TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
    event_id TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    evidence_reference TEXT NOT NULL,
    payload TEXT NOT NULL,
    previous_hash TEXT NOT NULL,
    event_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def _row_to_dict(row):
    return dict(row) if row is not None else None


class Store:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # -- sandboxes -----------------------------------------------------
    def insert_sandbox(self, rec: dict) -> None:
        self.conn.execute(
            "INSERT INTO sandboxes VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (rec["sandbox_id"], rec["name"], rec["profile"], rec["scope"],
             rec["status"], rec["cpu_seconds"], rec["memory_mb"],
             rec["disk_mb"], rec["timeout_seconds"], rec["network_enabled"],
             rec["runtime"], json.dumps(rec.get("command")),
             rec.get("source_hash"), rec["created_at"], rec["updated_at"]))
        self.conn.commit()

    def get_sandbox(self, sandbox_id: str) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM sandboxes WHERE sandbox_id=?", (sandbox_id,)).fetchone()
        rec = _row_to_dict(row)
        if rec:
            rec["command"] = json.loads(rec["command"]) if rec["command"] else None
        return rec

    def list_sandboxes(self) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM sandboxes ORDER BY created_at").fetchall()
        out = []
        for row in rows:
            rec = dict(row)
            rec["command"] = json.loads(rec["command"]) if rec["command"] else None
            out.append(rec)
        return out

    def update_sandbox(self, sandbox_id: str, **fields) -> None:
        from .audit import utc_now
        fields["updated_at"] = utc_now()
        cols = ", ".join(f"{k}=?" for k in fields)
        self.conn.execute(
            f"UPDATE sandboxes SET {cols} WHERE sandbox_id=?",
            (*fields.values(), sandbox_id))
        self.conn.commit()

    # -- executions -----------------------------------------------------
    def insert_execution(self, rec: dict) -> None:
        self.conn.execute(
            "INSERT INTO executions VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (rec["execution_id"], rec["sandbox_id"], json.dumps(rec["command"]),
             rec["returncode"], int(rec["timed_out"]), rec["stdout"],
             rec["stderr"], rec.get("fault"), rec["started_at"],
             rec["finished_at"], rec["duration_ms"], rec.get("audit_event_id")))
        self.conn.commit()

    def list_executions(self, sandbox_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM executions WHERE sandbox_id=? ORDER BY started_at",
            (sandbox_id,)).fetchall()
        out = []
        for row in rows:
            rec = dict(row)
            rec["command"] = json.loads(rec["command"])
            out.append(rec)
        return out

    # -- simulations ---------------------------------------------------
    def insert_simulation(self, rec: dict) -> None:
        self.conn.execute(
            "INSERT INTO simulations VALUES (?,?,?,?,?,?,?,?,?,?)",
            (rec["simulation_id"], rec["sandbox_id"], json.dumps(rec["scenario"]),
             rec["fault"], rec["status"], json.dumps(rec["steps"]),
             int(rec["recovery_attempted"]), rec.get("recovery_status"),
             rec["created_at"], rec.get("audit_event_id")))
        self.conn.commit()

    def list_simulations(self, sandbox_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM simulations WHERE sandbox_id=? ORDER BY created_at",
            (sandbox_id,)).fetchall()
        out = []
        for row in rows:
            rec = dict(row)
            rec["scenario"] = json.loads(rec["scenario"])
            rec["steps"] = json.loads(rec["steps"])
            out.append(rec)
        return out

    # -- snapshots -----------------------------------------------------
    def insert_snapshot(self, rec: dict) -> None:
        self.conn.execute(
            "INSERT INTO snapshots VALUES (?,?,?,?,?,?,?,?,?)",
            (rec["snapshot_id"], rec["sandbox_id"], rec["label"], rec["kind"],
             json.dumps(rec["manifest"]), json.dumps(rec["env_config"]),
             json.dumps(rec["params"]), rec["created_at"],
             rec.get("audit_event_id")))
        self.conn.commit()

    def get_snapshot(self, snapshot_id: str) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM snapshots WHERE snapshot_id=?", (snapshot_id,)).fetchone()
        rec = _row_to_dict(row)
        if rec:
            for key in ("manifest", "env_config", "params"):
                rec[key] = json.loads(rec[key])
        return rec

    def list_snapshots(self, sandbox_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM snapshots WHERE sandbox_id=? ORDER BY created_at",
            (sandbox_id,)).fetchall()
        out = []
        for row in rows:
            rec = dict(row)
            for key in ("manifest", "env_config", "params"):
                rec[key] = json.loads(rec[key])
            out.append(rec)
        return out

    # -- scenarios -----------------------------------------------------
    def insert_scenario(self, rec: dict) -> None:
        self.conn.execute(
            "INSERT INTO scenarios VALUES (?,?,?,?,?,?,?,?)",
            (rec["scenario_id"], rec["sandbox_id"], rec["fault"],
             int(rec["approved"]), rec["approved_by"], rec["target"],
             rec["scope"], rec["created_at"]))
        self.conn.commit()

    # -- audit ---------------------------------------------------------
    def insert_audit(self, rec: dict) -> None:
        self.conn.execute(
            "INSERT INTO audit VALUES (?,?,?,?,?,?,?,?,?)",
            (rec["event_id"], rec["event_type"], rec["actor_id"],
             rec["subject_id"], rec["evidence_reference"],
             json.dumps(rec["payload"]), rec["previous_hash"],
             rec["event_hash"], rec["created_at"]))
        self.conn.commit()

    def last_audit_event(self) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM audit ORDER BY rowid DESC LIMIT 1").fetchone()
        return _row_to_dict(row)

    def list_audit(self, subject_id: str | None = None) -> list[dict]:
        if subject_id:
            rows = self.conn.execute(
                "SELECT * FROM audit WHERE subject_id=? ORDER BY rowid",
                (subject_id,)).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM audit ORDER BY rowid").fetchall()
        out = []
        for row in rows:
            rec = dict(row)
            rec["payload"] = json.loads(rec["payload"])
            out.append(rec)
        return out
