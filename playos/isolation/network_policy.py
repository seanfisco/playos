"""Network policy for the local restricted sandbox.

Network is DISABLED by default. This module enforces that in three
ways, and tests all three:

1. The child environment is scrubbed: no proxy variables, no
   credential-like variables, no host network configuration is passed
   through.
2. Source code is statically scanned before execution: network
   imports (socket, urllib, requests, http.client, ftplib, smtplib,
   telnetlib) and ``os.system`` are rejected while network is disabled.
   True network-namespace isolation requires Docker and is NOT claimed
   here — see SANDBOX_SECURITY.md.
3. Enabling network is a privileged operation: it requires SAIL
   authorization. The SAIL adapter is UNINTEGRATED in Genesis, so any
   request to enable network fails closed (GOVERNANCE_DENIED).
"""
from __future__ import annotations

import re

from ..errors import PlayOSError

CREDENTIAL_ENV_RE = re.compile(
    r"(_TOKEN|_KEY|_SECRET|_PASSWORD|_PASSWD|AWS_|SSH_|GITHUB_|GITLAB_)",
    re.I)

# Network-capable imports rejected while network is disabled.
BANNED_NETWORK_IMPORTS = (
    "socket", "urllib", "requests", "http.client",
    "ftplib", "smtplib", "telnetlib", "websocket", "aiohttp", "httpx",
)

# Dangerous execution primitives rejected in sandbox source in all cases.
BANNED_EXECUTION = ("os.system", "os.popen", "subprocess")


def clean_env(base_env: dict) -> dict[str, str]:
    """Scrub the host environment for the child process."""
    env = {k: v for k, v in base_env.items()
           if not CREDENTIAL_ENV_RE.search(k)}
    for key in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY",
                "ALL_PROXY", "all_proxy", "NO_PROXY", "no_proxy"):
        env.pop(key, None)
    env["PLAYOS_SANDBOX"] = "1"
    env["PLAYOS_NETWORK"] = "off"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PATH"] = "/usr/local/bin:/usr/bin:/bin"
    return env


def scan_source_for_network(source: str) -> list[str]:
    """Return the banned network imports found in ``source``."""
    found: list[str] = []
    for line in source.splitlines():
        stripped = line.strip()
        for banned in BANNED_NETWORK_IMPORTS:
            if re.match(rf"import\s+{re.escape(banned)}\b", stripped) or \
               re.match(rf"from\s+{re.escape(banned)}\b", stripped) or \
               re.match(rf"from\s+{re.escape(banned)}\.", stripped):
                found.append(banned)
    return sorted(set(found))


def scan_source_for_banned_execution(source: str) -> list[str]:
    """Return banned execution primitives found in ``source``."""
    found: list[str] = []
    for line in source.splitlines():
        stripped = line.strip()
        for banned in BANNED_EXECUTION:
            if banned == "subprocess":
                if re.match(r"import\s+subprocess\b", stripped) or \
                   re.match(r"from\s+subprocess\b", stripped):
                    found.append(banned)
            elif banned in stripped:
                found.append(banned)
    return sorted(set(found))


def check_network_request(network_enabled: bool, sail_adapter) -> None:
    """Enabling network is privileged and requires SAIL authorization.

    SAIL is UNINTEGRATED in Genesis, so this always fails closed.
    """
    if not network_enabled:
        return
    decision = sail_adapter.request_authorization(
        principal_id="service:playos",
        capability="playos.network.enable",
        resource_scope=["sandbox:network"],
    )
    raise PlayOSError(
        "GOVERNANCE_DENIED",
        "network access requires SAIL authorization; SAIL is UNINTEGRATED "
        "in Genesis, so the request is denied",
        detail={"sail_decision": decision},
    )
