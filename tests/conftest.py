"""Shared fixtures for the PlayOS test suite.

Every test gets a fresh app instance backed by temporary directories,
so no test touches the real project database or sandbox tree.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from playos.main import PlayOSApp, create_app

HELLO_SCRIPT = "print('hello from sandbox')\n"

FAULT_AWARE_SCRIPT = (
    "import os, sys\n"
    "if os.environ.get('PLAYOS_FAULT') == 'network_interruption':\n"
    "    print('network interrupted', file=sys.stderr); sys.exit(7)\n"
    "if os.environ.get('PLAYOS_FAULT_DEPENDENCY') == 'missing':\n"
    "    print('dependency missing', file=sys.stderr); sys.exit(3)\n"
    "if os.environ.get('PLAYOS_SERVICE_AVAILABLE') == '0':\n"
    "    print('service down', file=sys.stderr); sys.exit(4)\n"
    "if os.environ.get('PLAYOS_DB_AVAILABLE') == '0':\n"
    "    print('db down', file=sys.stderr); sys.exit(5)\n"
    "if os.environ.get('PLAYOS_INPUT_VALID') == '0':\n"
    "    print('invalid input', file=sys.stderr); sys.exit(6)\n"
    "print('ok')\n"
)

ALWAYS_FAIL_SCRIPT = "import sys\nprint('always fails', file=sys.stderr)\nsys.exit(1)\n"

WRITE_WORK_SCRIPT = (
    "from pathlib import Path\n"
    "Path('output.txt').write_text('written by workload')\n"
    "print('wrote output')\n"
)

SLEEP_SCRIPT = "import time\ntime.sleep(30)\nprint('done')\n"

HOG_SCRIPT = "x = bytearray(512 * 1024 * 1024)\nprint('allocated')\n"

NETWORK_SCRIPT = "import socket\nprint(socket.gethostname())\n"

WRITE_SRC_SCRIPT = "open(__file__, 'a').write('# appended')\nprint('wrote src')\n"

ENV_LEAK_SCRIPT = (
    "import os\n"
    "print(os.environ.get('PLAYOS_TEST_TOKEN', 'ABSENT'))\n"
    "print(os.environ.get('http_proxy', 'NO_PROXY'))\n"
)


@pytest.fixture()
def tmp_services(tmp_path):
    return PlayOSApp(
        db_path=tmp_path / "test.db",
        sandbox_root=tmp_path / "sandboxes",
        snapshot_dir=tmp_path / "snapshots",
    )


@pytest.fixture()
def client(tmp_services):
    app = create_app(
        db_path=tmp_services.db_path,
        sandbox_root=tmp_services.sandbox_root,
        snapshot_dir=tmp_services.snapshot_dir,
    )
    with TestClient(app) as c:
        yield c


def make_sandbox(client, **overrides):
    body = {"name": "test-sandbox", "scope": "test:playos",
            "profile": "host"}
    body.update(overrides)
    if body["profile"] == "mobile":
        # Mobile caps are lower than the host defaults.
        body.setdefault("cpu_seconds", 30)
        body.setdefault("memory_mb", 256)
    resp = client.post("/api/v1/sandboxes", json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


def approved_scenario(fault, recovery=False):
    return {"fault": fault, "approved": True, "approved_by": "human:sean",
            "target": "sandbox", "scope": "test:playos", "recovery": recovery}
