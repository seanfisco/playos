"""Sandbox isolation, resource limits, governance, and cleanup tests."""
from __future__ import annotations

import os

import pytest

from conftest import (
    ENV_LEAK_SCRIPT, HELLO_SCRIPT, HOG_SCRIPT, NETWORK_SCRIPT,
    SLEEP_SCRIPT, WRITE_SRC_SCRIPT, WRITE_WORK_SCRIPT, make_sandbox)
from playos.isolation.filesystem_isolation import resolve_within
from playos.errors import PlayOSError


def test_create_and_get_sandbox(client):
    sb = make_sandbox(client, source_files={"main.py": HELLO_SCRIPT})
    assert sb["status"] == "CREATED"
    assert sb["runtime"] == "local-restricted"
    assert sb["network_enabled"] is False
    assert sb["source_hash"] is not None
    got = client.get(f"/api/v1/sandboxes/{sb['sandbox_id']}")
    assert got.status_code == 200
    assert got.json()["sandbox_id"] == sb["sandbox_id"]


def test_create_requires_scope(client):
    resp = client.post("/api/v1/sandboxes",
                       json={"name": "x", "scope": "", "profile": "host"})
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "VALIDATION_FAILED"


def test_execute_hello(client):
    sb = make_sandbox(client, source_files={"main.py": HELLO_SCRIPT})
    resp = client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/execute",
                       json={"entrypoint": "main.py"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["returncode"] == 0
    assert body["timed_out"] is False
    assert "hello from sandbox" in body["stdout"]
    assert body["audit_event_id"]


def test_execute_unknown_sandbox_404(client):
    resp = client.post("/api/v1/sandboxes/nope/execute",
                       json={"command": ["python", "-c", "print(1)"]})
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "NOT_FOUND"


def test_filesystem_escape_rejected():
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        with pytest.raises(PlayOSError) as exc:
            resolve_within(root, "../../etc/passwd")
        assert exc.value.code == "VALIDATION_FAILED"
        with pytest.raises(PlayOSError):
            resolve_within(root, "/etc/passwd")


def test_entrypoint_escape_rejected(client):
    sb = make_sandbox(client, source_files={"main.py": HELLO_SCRIPT})
    resp = client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/execute",
                       json={"entrypoint": "../main.py"})
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "VALIDATION_FAILED"


def test_source_is_read_only(client, tmp_services):
    sb = make_sandbox(client, source_files={"main.py": WRITE_SRC_SCRIPT})
    # The read-only mechanism is the permission bits themselves: verify
    # src/ is 0o555 and files are 0o444 after provisioning. (A runtime
    # write attempt is only meaningful when not running as root, since
    # root bypasses permission bits.)
    src_dir = tmp_services.sandbox_root / sb["sandbox_id"] / "src"
    import stat
    assert stat.S_IMODE(os.stat(src_dir).st_mode) == 0o555
    assert stat.S_IMODE(os.stat(src_dir / "main.py").st_mode) == 0o444
    if os.geteuid() != 0:
        resp = client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/execute",
                           json={"entrypoint": "main.py"})
        assert resp.status_code == 200
        assert resp.json()["returncode"] != 0
        assert "PermissionError" in resp.json()["stderr"]


def test_work_dir_is_writable_and_snapshot_visible(client):
    sb = make_sandbox(client, source_files={"main.py": WRITE_WORK_SCRIPT})
    resp = client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/execute",
                       json={"entrypoint": "main.py"})
    assert resp.json()["returncode"] == 0
    snap = client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/snapshot",
                       json={"label": "after-write"})
    assert snap.status_code == 201
    assert "output.txt" in snap.json()["manifest"]["work"]


def test_network_import_rejected(client):
    sb = make_sandbox(client, source_files={"main.py": NETWORK_SCRIPT})
    resp = client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/execute",
                       json={"entrypoint": "main.py"})
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "VALIDATION_FAILED"
    assert "socket" in resp.json()["error"]["message"]


def test_network_enabled_fails_closed(client):
    resp = client.post("/api/v1/sandboxes",
                       json={"name": "net", "scope": "test:playos",
                             "network_enabled": True})
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "GOVERNANCE_DENIED"


def test_env_is_scrubbed(client, monkeypatch):
    monkeypatch.setenv("PLAYOS_TEST_TOKEN", "should-not-leak")
    monkeypatch.setenv("http_proxy", "http://proxy.example:8080")
    sb = make_sandbox(client, source_files={"main.py": ENV_LEAK_SCRIPT})
    resp = client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/execute",
                       json={"entrypoint": "main.py"})
    assert resp.json()["returncode"] == 0
    assert "ABSENT" in resp.json()["stdout"]
    assert "NO_PROXY" in resp.json()["stdout"]
    assert "should-not-leak" not in resp.json()["stdout"]
    assert "proxy.example" not in resp.json()["stdout"]


def test_memory_exhaustion_kills_workload(client):
    sb = make_sandbox(client, memory_mb=128,
                      source_files={"main.py": HOG_SCRIPT})
    resp = client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/execute",
                       json={"entrypoint": "main.py"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["returncode"] != 0
    assert "MemoryError" in body["stderr"]
    # Failure is still recorded as evidence.
    report = client.get(f"/api/v1/sandboxes/{sb['sandbox_id']}/report")
    assert len(report.json()["executions"]) == 1
    assert report.json()["audit_chain_valid"] is True


def test_execution_timeout(client):
    sb = make_sandbox(client, source_files={"main.py": SLEEP_SCRIPT})
    resp = client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/execute",
                       json={"entrypoint": "main.py", "timeout_seconds": 2})
    assert resp.status_code == 200
    body = resp.json()
    assert body["timed_out"] is True
    assert body["duration_ms"] < 10000


def test_limits_above_caps_rejected(client):
    resp = client.post("/api/v1/sandboxes",
                       json={"name": "big", "scope": "test:playos",
                             "memory_mb": 2048})
    assert resp.status_code == 422
    resp = client.post("/api/v1/sandboxes",
                       json={"name": "big", "scope": "test:playos",
                             "profile": "mobile", "memory_mb": 512})
    assert resp.status_code == 422  # mobile cap is 256 MB
    sb = make_sandbox(client, profile="mobile")
    assert sb["profile"] == "mobile"
    assert sb["memory_mb"] <= 256


def test_destroy_removes_work_tree_but_keeps_evidence(client, tmp_services):
    sb = make_sandbox(client, source_files={"main.py": HELLO_SCRIPT})
    client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/execute",
                json={"entrypoint": "main.py"})
    resp = client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/destroy")
    assert resp.status_code == 200
    assert resp.json()["status"] == "DESTROYED"
    root = tmp_services.sandbox_root / sb["sandbox_id"]
    assert not root.exists()
    # Evidence survives destruction.
    report = client.get(f"/api/v1/sandboxes/{sb['sandbox_id']}/report")
    assert report.status_code == 200
    assert len(report.json()["executions"]) == 1
    assert len(report.json()["audit"]) >= 2
    # Executing a destroyed sandbox is a conflict.
    resp = client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/execute",
                       json={"entrypoint": "main.py"})
    assert resp.status_code == 409


def test_sail_adapter_fails_closed(tmp_services):
    decision = tmp_services.sail.request_authorization(
        "service:playos", "playos.network.enable", ["sandbox:network"])
    assert decision["decision"] == "DENIED"
    assert decision["verification_status"] == "UNKNOWN"
    assert tmp_services.sail.integration_status()["status"] == "UNINTEGRATED"
    lease = tmp_services.sail.check_lease({"lease_id": "fake"})
    assert lease["valid"] is False


def test_synapse_adapter_fails_closed(tmp_services):
    result = tmp_services.synapse.record_event({"event_type": "X"})
    assert result["recorded"] is False
    assert result["status"] == "UNINTEGRATED"
    pkg = tmp_services.synapse.evidence_package()
    assert pkg["synapse_recorded"] is False
    assert all(e["synapse_recorded"] is False for e in pkg["events"])
