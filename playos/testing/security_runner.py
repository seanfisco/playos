"""Security runner: deterministic static scans of sandbox source.

Findings use the Aegis finding shape (CONTRACTS.md section 6) but
are LOCAL PlayOS findings: Aegis is UNINTEGRATED in Genesis, so
``verification_status`` is always "UNKNOWN" and the source is
``playos-security-runner``. UNKNOWN is never HEALTHY. No finding
here authorizes or blocks anything by itself; the caller decides
what to do with them, and privileged action still needs SAIL.

Checks (all deterministic, no model):
- network imports in source (socket, urllib, requests, ...)
- banned execution primitives (os.system, os.popen, subprocess)
- credential-like assignments in source (api_key =, password =, ...)
- world-writable files in the sandbox tree
- absolute host paths referenced in source (e.g. /etc, /home)
"""
from __future__ import annotations

import os
import re
import stat
import uuid
from pathlib import Path

from ..isolation.network_policy import (
    BANNED_NETWORK_IMPORTS, scan_source_for_banned_execution,
    scan_source_for_network)

CREDENTIAL_ASSIGN_RE = re.compile(
    r"(?i)\b(api[_-]?key|password|passwd|secret|token)\s*=\s*['\"][^'\"]+['\"]")
HOST_PATH_RE = re.compile(r"['\"](/etc/|/home/|/root/|/var/|~\/)")


def _finding(category: str, severity: str, subject_id: str,
             description: str, recommended_action: str) -> dict:
    return {
        "finding_id": str(uuid.uuid4()),
        "category": category,
        "severity": severity,
        "subject_id": subject_id,
        "description": description,
        "evidence_references": [],
        "verification_status": "UNKNOWN",
        "recommended_action": recommended_action,
        "requires_human_approval": True,
        "source": "playos-security-runner",
    }


class SecurityRunner:
    def __init__(self, sandbox_root: Path):
        self.sandbox_root = Path(sandbox_root)

    def run(self, sandbox: dict) -> dict:
        src_dir = self.sandbox_root / sandbox["sandbox_id"] / "src"
        findings: list[dict] = []
        if src_dir.exists():
            for path in sorted(src_dir.rglob("*")):
                if path.is_dir():
                    mode = stat.S_IMODE(os.stat(path).st_mode)
                    if mode & 0o002:
                        findings.append(_finding(
                            "world_writable_directory", "MEDIUM",
                            sandbox["sandbox_id"],
                            f"world-writable directory: {path.name}",
                            "remove world-writable permission"))
                    continue
                if path.is_symlink():
                    findings.append(_finding(
                        "symlink_in_source", "LOW", sandbox["sandbox_id"],
                        f"symlink in source tree: {path.name}",
                        "review symlink target; symlinks are not followed"))
                    continue
                mode = stat.S_IMODE(os.stat(path).st_mode)
                if mode & 0o002:
                    findings.append(_finding(
                        "world_writable_file", "MEDIUM",
                        sandbox["sandbox_id"],
                        f"world-writable file: {path.name}",
                        "remove world-writable permission"))
                if path.suffix != ".py":
                    continue
                text = path.read_text(encoding="utf-8", errors="replace")
                for banned in scan_source_for_network(text):
                    findings.append(_finding(
                        "network_import", "HIGH", sandbox["sandbox_id"],
                        f"network import '{banned}' in {path.name} "
                        f"(network disabled by default)",
                        "remove the network import or request SAIL "
                        "authorization for network access"))
                for banned in scan_source_for_banned_execution(text):
                    findings.append(_finding(
                        "banned_execution", "HIGH", sandbox["sandbox_id"],
                        f"banned execution primitive '{banned}' in {path.name}",
                        "remove the banned primitive"))
                if CREDENTIAL_ASSIGN_RE.search(text):
                    findings.append(_finding(
                        "credential_in_source", "CRITICAL",
                        sandbox["sandbox_id"],
                        f"credential-like assignment in {path.name}",
                        "remove the credential; use environment configuration"))
                if HOST_PATH_RE.search(text):
                    findings.append(_finding(
                        "host_path_reference", "MEDIUM",
                        sandbox["sandbox_id"],
                        f"absolute host path referenced in {path.name}",
                        "use paths inside the sandbox only"))
        return {
            "sandbox_id": sandbox["sandbox_id"],
            "findings": findings,
            "finding_count": len(findings),
            "critical": sum(1 for f in findings if f["severity"] == "CRITICAL"),
            "high": sum(1 for f in findings if f["severity"] == "HIGH"),
        }
