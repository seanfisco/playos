"""API, ALIR, audit-chain, and offline-requirement tests."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from conftest import HELLO_SCRIPT, make_sandbox
from playos.integrations.alir_client import (
    ALIRClient, ALIRRequest, CoreMLProvider, DeterministicProvider,
    FoundationModelsProvider, SpeechProvider, VisionProvider)


def test_health_and_version(client):
    health = client.get("/health").json()
    assert health["status"] == "ok"
    assert health["version"] == "1.0.0"
    assert health["alir_version"] == "1.0"
    assert health["runtime"] == "local-restricted"
    assert health["docker_available"] is False
    assert health["sail"] == "UNINTEGRATED"
    assert health["synapse"] == "UNINTEGRATED"
    assert health["offline"] is True
    version = client.get("/api/v1/version").json()
    assert version["version"] == "1.0.0"
    assert version["alir_version"] == "1.0"
    assert version["contract_version"] == "1.0"


def test_list_sandboxes(client):
    make_sandbox(client, name="one")
    make_sandbox(client, name="two")
    resp = client.get("/api/v1/sandboxes")
    assert resp.status_code == 200
    names = [s["name"] for s in resp.json()]
    assert names == ["one", "two"]


def test_report_includes_executions_simulations_snapshots_audit(client):
    sb = make_sandbox(client, source_files={"main.py": HELLO_SCRIPT})
    client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/execute",
                json={"entrypoint": "main.py"})
    client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/snapshot",
                json={"label": "s1"})
    report = client.get(f"/api/v1/sandboxes/{sb['sandbox_id']}/report")
    assert report.status_code == 200
    body = report.json()
    assert len(body["executions"]) == 1
    assert len(body["snapshots"]) == 1
    assert len(body["audit"]) >= 3
    assert body["audit_chain_valid"] is True
    # ALIR analysis is present, deterministic, and labelled INFERRED.
    assert body["analysis"] is not None
    assert body["analysis"]["output"]["outcome"] == "SUCCESS"
    assert body["analysis"]["output"]["label"] == "INFERRED"


def test_report_without_alir_still_works(client):
    """ALIR is never on the critical path: report works with only stubs."""
    from playos.integrations.alir_client import ALIRClient
    services = client.app.state.services
    stub_client = ALIRClient(audit=None, providers=[
        FoundationModelsProvider(), CoreMLProvider(),
        VisionProvider(), SpeechProvider()])
    original = services.alir
    services.alir = stub_client
    try:
        sb = make_sandbox(client, source_files={"main.py": HELLO_SCRIPT})
        client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/execute",
                    json={"entrypoint": "main.py"})
        report = client.get(f"/api/v1/sandboxes/{sb['sandbox_id']}/report")
        assert report.status_code == 200
        assert report.json()["analysis"] is None
        assert report.json()["audit_chain_valid"] is True
    finally:
        services.alir = original


def test_evidence_endpoint_exposes_unrecorded_package(client):
    sb = make_sandbox(client, source_files={"main.py": HELLO_SCRIPT})
    client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/execute",
                json={"entrypoint": "main.py"})
    pkg = client.get(f"/api/v1/sandboxes/{sb['sandbox_id']}/evidence").json()
    assert pkg["synapse_recorded"] is False
    assert pkg["count"] >= 2
    assert all(e["synapse_recorded"] is False for e in pkg["events"])
    assert pkg["events"][0]["schema_version"] == "1.0"


def test_error_envelope_shape(client):
    resp = client.get("/api/v1/sandboxes/does-not-exist")
    assert resp.status_code == 404
    body = resp.json()
    assert body["envelope_version"] == "1.0"
    assert body["kind"] == "ERROR"
    assert body["error"]["code"] == "NOT_FOUND"
    assert body["error"]["correlation_id"]
    assert body["error"]["retryable"] is False


def test_audit_chain_verifies_and_detects_tampering(tmp_services):
    audit = tmp_services.audit
    audit.append("TEST_EVENT", actor_id="agent:muse", subject_id="s1",
                 payload={"n": 1})
    audit.append("TEST_EVENT", actor_id="agent:muse", subject_id="s1",
                 payload={"n": 2})
    assert audit.verify_chain()["valid"] is True
    # Tamper with a stored record: the chain must detect it.
    tmp_services.store.conn.execute(
        "UPDATE audit SET payload='{\"n\": 99}' WHERE payload LIKE '%\"n\": 1%'")
    tmp_services.store.conn.commit()
    result = audit.verify_chain()
    assert result["valid"] is False
    assert result["first_bad_event_id"] is not None


def test_alir_apple_providers_are_unavailable_stubs():
    for cls in (FoundationModelsProvider, CoreMLProvider,
                VisionProvider, SpeechProvider):
        provider = cls()
        assert provider.available() is False
        response = provider.generate(ALIRRequest(task="classify-execution",
                                                 input={}))
        assert response.status == "UNAVAILABLE"
        assert response.confidence is None


def test_alir_deterministic_provider_classifies(tmp_services):
    provider = DeterministicProvider()
    assert provider.available() is True
    assert provider.generate(ALIRRequest(
        task="classify-execution",
        input={"returncode": 0, "timed_out": False})).output["outcome"] == "SUCCESS"
    assert provider.generate(ALIRRequest(
        task="classify-execution",
        input={"returncode": 1, "timed_out": False})).output["outcome"] == "FAILED"
    assert provider.generate(ALIRRequest(
        task="classify-execution",
        input={"returncode": -1, "timed_out": True})).output["outcome"] == "TIMEOUT"
    assert provider.generate(ALIRRequest(
        task="classify-execution",
        input={"returncode": 1, "timed_out": False,
               "stderr": "MemoryError"})).output["outcome"] == "RESOURCE_EXHAUSTED"


def test_alir_deterministic_provider_refuses_free_text(tmp_services):
    provider = DeterministicProvider()
    response = provider.generate(ALIRRequest(
        task="write-a-poem", input={"topic": "sandboxes"}))
    assert response.status == "REFUSED"


def test_alir_inference_is_audited(tmp_services):
    client = tmp_services.alir
    before = len(tmp_services.store.list_audit())
    response = client.generate(ALIRRequest(
        provider_id="deterministic", task="summarize-run",
        input={"executions": [{"returncode": 0}], "simulations": []}),
        subject_id="test-subject")
    assert response.status == "OK"
    assert response.output["executions"] == 1
    assert response.audit_reference is not None
    events = tmp_services.store.list_audit()
    assert len(events) == before + 1
    last = events[-1]
    assert last["event_type"] == "INFERENCE_RECORDED"
    assert last["payload"]["input_hash"]
    assert last["payload"]["output_hash"]
    assert "input" not in last["payload"]  # hashes only, never raw input


def test_alir_availability_monitor(tmp_services):
    report = tmp_services.alir.availability()
    assert report["deterministic"]["available"] is True
    assert report["foundation-models"]["available"] is False
    assert report["foundation-models"]["reason"] == "UNAVAILABLE_NO_HARDWARE"
    assert report["core-ml"]["available"] is False
    assert report["vision"]["available"] is False
    assert report["speech"]["available"] is False


def test_alir_availability_endpoint(client):
    resp = client.get("/api/v1/alir/availability")
    assert resp.status_code == 200
    assert resp.json()["providers"]["deterministic"]["available"] is True


def test_offline_no_network_imports_in_app_code():
    """Offline requirement: the app itself makes no network calls.

    Scans every PlayOS source file for network-capable imports.
    (String mentions inside the network-policy scanner itself are
    fine — only actual import statements count.)
    """
    base = Path(__file__).resolve().parent.parent / "playos"
    import_re = re.compile(
        r"^\s*(import|from)\s+(socket|urllib|requests|httpx|aiohttp|ftplib|smtplib)\b",
        re.M)
    offenders = []
    for path in sorted(base.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        if import_re.search(text):
            offenders.append(str(path))
    assert offenders == []


def test_offline_no_remote_calls_in_health(client):
    """Health reports offline mode; nothing in the stack phones home."""
    health = client.get("/health").json()
    assert health["offline"] is True
    assert health["runtime"] == "local-restricted"


def test_deterministic_execution_needs_no_model(client):
    """Offline requirement 12/13: execution works with ALIR disabled."""
    services = client.app.state.services
    original = services.alir
    services.alir = ALIRClient(audit=None, providers=[
        FoundationModelsProvider()])
    try:
        sb = make_sandbox(client, source_files={"main.py": HELLO_SCRIPT})
        resp = client.post(f"/api/v1/sandboxes/{sb['sandbox_id']}/execute",
                           json={"entrypoint": "main.py"})
        assert resp.status_code == 200
        assert resp.json()["returncode"] == 0
    finally:
        services.alir = original
