"""Error envelope per INTEGRATION_CONTRACT.md section 6.

All cross-service errors use one envelope. Codes used here are from
the contract taxonomy; nothing here carries secrets or full payloads.
"""
from __future__ import annotations

import uuid

ERROR_STATUSES = {
    "UNAUTHORIZED": 401,
    "FORBIDDEN": 403,
    "LEASE_MISSING": 403,
    "LEASE_EXPIRED": 403,
    "LEASE_REVOKED": 403,
    "GOVERNANCE_DENIED": 403,
    "GOVERNANCE_HOLD": 409,
    "EVIDENCE_INVALID": 422,
    "EVIDENCE_UNKNOWN": 422,
    "VERSION_UNSUPPORTED": 422,
    "VALIDATION_FAILED": 422,
    "NOT_FOUND": 404,
    "CONFLICT": 409,
    "SERVICE_UNAVAILABLE": 503,
    "TIMEOUT": 504,
}


class PlayOSError(Exception):
    """An error that maps directly onto the contract error envelope."""

    def __init__(self, code: str, message: str, detail: dict | None = None,
                 correlation_id: str | None = None):
        if code not in ERROR_STATUSES:
            raise ValueError(f"unknown error code: {code}")
        self.code = code
        self.message = message
        self.detail = detail or {}
        self.correlation_id = correlation_id or str(uuid.uuid4())
        self.status = ERROR_STATUSES[code]
        super().__init__(f"{code}: {message}")


def error_envelope(exc: PlayOSError) -> dict:
    return {
        "envelope_version": "1.0",
        "kind": "ERROR",
        "error": {
            "code": exc.code,
            "message": exc.message,
            "retryable": exc.code in ("SERVICE_UNAVAILABLE", "TIMEOUT"),
            "correlation_id": exc.correlation_id,
            "detail": exc.detail,
        },
    }
