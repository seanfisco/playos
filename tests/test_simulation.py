"""Simulation, snapshot, checkpoint, and rollback tests."""
from __future__ import annotations

import pytest

from conftest import (
    ALWAYS_FAIL_SCRIPT, FAULT_AWARE_SCRIPT, HELLO_SCRIPT,
    HOG_SCRIPT, WRITE_WORK_SCRIPT, approved_scenario, make_sandbox)


def test_simulate_all_fault_types_fail_fault_aware_workload(client):
    for fault in ("dependency_failure", "service_interruption",
                  "network_interruption", "database_failure",
                  "invalid_input"):
        sb = make_sandbox(client,
                          source_files={"main.py": FAULT_AWARE_SCRIPT})
        resp = client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/simulate",
                           json={"scenario": approved_scenario(fault),
                                 "entrypoint": "main.py"})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["fault"] == fault
        assert body["status"] == "SIMULATED_FAILED", body
        assert body["recovery_attempted"] is False


def test_simulate_resource_exhaustion(client):
    sb = make_sandbox(client, source_files={"main.py": HOG_SCRIPT})
    resp = client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/simulate",
                       json={"scenario": approved_scenario(
                           "resource_exhaustion"),
                             "entrypoint": "main.py"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "SIMULATED_FAILED"


def test_simulate_passes_when_workload_handles_fault(client):
    sb = make_sandbox(client, source_files={"main.py": HELLO_SCRIPT})
    resp = client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/simulate",
                       json={"scenario": approved_scenario(
                           "service_interruption"),
                             "entrypoint": "main.py"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "SIMULATED_PASSED"


def test_simulate_requires_approval(client):
    sb = make_sandbox(client, source_files={"main.py": FAULT_AWARE_SCRIPT})
    unapproved = {"fault": "dependency_failure", "approved": False,
                  "approved_by": "", "target": "sandbox",
                  "scope": "test:playos", "recovery": False}
    resp = client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/simulate",
                       json={"scenario": unapproved, "entrypoint": "main.py"})
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "GOVERNANCE_DENIED"


def test_simulate_rejects_non_sandbox_target(client):
    sb = make_sandbox(client, source_files={"main.py": FAULT_AWARE_SCRIPT})
    scenario = {"fault": "dependency_failure", "approved": True,
                "approved_by": "human:sean", "target": "production",
                "scope": "test:playos", "recovery": False}
    resp = client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/simulate",
                       json={"scenario": scenario, "entrypoint": "main.py"})
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "GOVERNANCE_DENIED"


def test_simulate_rejects_scope_mismatch(client):
    sb = make_sandbox(client, source_files={"main.py": FAULT_AWARE_SCRIPT})
    scenario = {"fault": "dependency_failure", "approved": True,
                "approved_by": "human:sean", "target": "sandbox",
                "scope": "other:scope", "recovery": False}
    resp = client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/simulate",
                       json={"scenario": scenario, "entrypoint": "main.py"})
    assert resp.status_code == 422


def test_failed_simulation_recovery(client):
    sb = make_sandbox(client, source_files={"main.py": FAULT_AWARE_SCRIPT})
    resp = client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/simulate",
                       json={"scenario": approved_scenario(
                           "dependency_failure", recovery=True),
                             "entrypoint": "main.py"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "RECOVERED", body
    assert body["recovery_attempted"] is True
    assert body["recovery_status"] == "RECOVERED"
    steps = [s["step"] for s in body["steps"]]
    assert steps == ["inject_fault", "execute_under_fault", "clear_fault",
                     "execute_after_recovery"]


def test_failed_simulation_not_recovered(client):
    sb = make_sandbox(client, source_files={"main.py": ALWAYS_FAIL_SCRIPT})
    resp = client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/simulate",
                       json={"scenario": approved_scenario(
                           "service_interruption", recovery=True),
                             "entrypoint": "main.py"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "NOT_RECOVERED"
    assert body["recovery_status"] == "NOT_RECOVERED"


def test_snapshot_integrity_and_tamper_detection(client, tmp_services):
    sb = make_sandbox(client, source_files={"main.py": WRITE_WORK_SCRIPT})
    client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/execute",
                json={"entrypoint": "main.py"})
    snap = client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/snapshot",
                       json={"label": "before"}).json()
    # Tamper with a file after the snapshot.
    work_file = (tmp_services.sandbox_root / sb["sandbox_id"]
                 / "work" / "output.txt")
    work_file.write_text("tampered")
    verify = tmp_services.snapshots.verify_snapshot(snap["snapshot_id"])
    assert verify["valid"] is False
    assert any(m["file"] == "output.txt" and
               m["reason"] == "content changed since snapshot"
               for m in verify["mismatches"])
    # A fresh snapshot after the tamper verifies clean.
    snap2 = client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/snapshot",
                        json={"label": "after"}).json()
    assert tmp_services.snapshots.verify_snapshot(
        snap2["snapshot_id"])["valid"] is True
    # Compare detects the change between the two snapshots.
    diff = tmp_services.snapshots.compare_snapshots(
        snap["snapshot_id"], snap2["snapshot_id"])
    assert "work/output.txt" in diff["diff"]["changed"]


def test_snapshot_compare_detects_added_file(client, tmp_services):
    sb = make_sandbox(client, source_files={"main.py": HELLO_SCRIPT})
    snap_a = client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/snapshot",
                         json={"label": "a"}).json()
    client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/execute",
                json={"command": ["python", "-c",
                                  "open('output.txt','w').write('x')"]})
    snap_b = client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/snapshot",
                         json={"label": "b"}).json()
    diff = tmp_services.snapshots.compare_snapshots(
        snap_a["snapshot_id"], snap_b["snapshot_id"])
    assert "work/output.txt" in diff["diff"]["added"]


def test_checkpoint_and_rollback_reproduce(client, tmp_services):
    sb = make_sandbox(client, source_files={"main.py": WRITE_WORK_SCRIPT})
    client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/execute",
                json={"entrypoint": "main.py"})
    checkpoint = tmp_services.checkpoints.create_checkpoint(
        tmp_services.sandboxes.get(sb["sandbox_id"]), "pre-change")
    # Change state after the checkpoint.
    work_file = (tmp_services.sandbox_root / sb["sandbox_id"]
                 / "work" / "output.txt")
    work_file.write_text("changed after checkpoint")
    # Dry-run rollback reproduces the checkpoint without touching live state.
    sim = tmp_services.rollback.simulate(
        tmp_services.sandboxes.get(sb["sandbox_id"]),
        checkpoint["snapshot_id"])
    assert sim["status"] == "REPRODUCED"
    assert work_file.read_text() == "changed after checkpoint"
    # Apply the rollback: live state is restored and verified.
    applied = tmp_services.rollback.apply(
        tmp_services.sandboxes.get(sb["sandbox_id"]),
        checkpoint["snapshot_id"])
    assert applied["status"] == "REPRODUCED"
    assert work_file.read_text() == "written by workload"
    assert tmp_services.snapshots.verify_snapshot(
        checkpoint["snapshot_id"])["valid"] is True


def test_regression_runner(client, tmp_services):
    sb = make_sandbox(client, source_files={"main.py": HELLO_SCRIPT})
    sandbox = tmp_services.sandboxes.get(sb["sandbox_id"])
    cases = [
        {"name": "hello", "entrypoint": "main.py"},
        {"name": "always-fails",
         "command": ["python", "-c", "import sys; sys.exit(1)"]},
        {"name": "hello-again", "entrypoint": "main.py"},
    ]
    result = tmp_services.regression.run_suite(sandbox, cases)
    assert result["total"] == 3
    assert result["ran"] == 3
    assert result["passed"] == 2
    assert result["failed"] == 1
    assert result["stopped_early"] is False
    stopped = tmp_services.regression.run_suite(
        sandbox, cases, policy="stop-on-failure")
    assert stopped["ran"] == 2
    assert stopped["stopped_early"] is True


def test_security_runner_flags_banned_source(client, tmp_services):
    bad = ("import socket\n"
           "api_key = 'sk-live-should-not-exist'\n"
           "print('x')\n")
    sb = make_sandbox(client, source_files={"main.py": bad})
    sandbox = tmp_services.sandboxes.get(sb["sandbox_id"])
    result = tmp_services.security.run(sandbox)
    categories = {f["category"] for f in result["findings"]}
    assert "network_import" in categories
    assert "credential_in_source" in categories
    assert all(f["verification_status"] == "UNKNOWN"
               for f in result["findings"])
    assert result["critical"] == 1


def test_test_executor_parses_pytest_markers(client, tmp_services):
    sb = make_sandbox(client)
    sandbox = tmp_services.sandboxes.get(sb["sandbox_id"])
    result = tmp_services.test_executor.run_tests(
        sandbox, command=["python", "-c",
                          "print('2 passed, 1 failed')"])
    assert result["status"] == "PASSED"
    assert result["tests_passed"] == 2
    assert result["tests_failed"] == 1
