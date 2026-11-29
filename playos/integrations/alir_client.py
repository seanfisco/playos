"""ALIR client — implements the ALIR_SPEC v1.0 provider interface
locally in PlayOS.

Providers (ALIR_SPEC section 1):

- DeterministicProvider — LIVE. Rule-based, deterministic responses
  for tests and model-unavailable operation. It classifies execution
  outcomes and summarizes runs from structured data. It REFUSES
  free-text generation: a deterministic provider cannot generate
  language, and it never invents results.
- FoundationModelsProvider / CoreMLProvider / VisionProvider /
  SpeechProvider — STUBS. available() is False on this Linux VM
  (no Apple hardware); generate() returns UNAVAILABLE. On-device
  validation is outstanding until Apple hardware runs them.

Rules enforced here (ALIR_SPEC sections 0, 2, 5, 6):

- No ALIR call is on the critical path of a deterministic operation:
  execution, validation, hashing, and audit never call ALIR.
- No ALIR output is stored as a verified fact: outputs are labelled
  INFERRED and carry confidence=null unless the deterministic
  provider computed it from structured data.
- Every inference call produces an audit record (input hash, output
  hash, provider, status) in the local hash-chained audit log;
  the Synapse adapter is UNINTEGRATED, so synapse_recorded=false.
- No request contains credentials, API keys, or secrets. Context is
  assembled from local records only.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field

from ..audit import canonical, sha256_hex


def _hash(obj) -> str:
    return sha256_hex(canonical(obj))


@dataclass
class ALIRRequest:
    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    provider_id: str = "deterministic"
    task: str = ""
    input: dict = field(default_factory=dict)
    output_schema: dict = field(default_factory=dict)
    context_references: list = field(default_factory=list)
    max_tokens: int = 0
    deterministic_fallback: bool = True


@dataclass
class ALIRResponse:
    request_id: str
    provider_id: str
    status: str  # OK | UNAVAILABLE | REFUSED | ERROR
    output: dict
    confidence: float | None
    provenance: dict
    audit_reference: str | None = None


class ALIRProvider:
    provider_id: str = "base"

    def available(self) -> bool:
        return False

    def capabilities(self) -> list[str]:
        return []

    def generate(self, request: ALIRRequest) -> ALIRResponse:
        raise NotImplementedError


class _AppleStubProvider(ALIRProvider):
    """Stub for an Apple-platform provider with no hardware here."""

    def __init__(self, provider_id: str, reason: str):
        self.provider_id = provider_id
        self._reason = reason

    def available(self) -> bool:
        return False

    def capabilities(self) -> list[str]:
        return []

    def generate(self, request: ALIRRequest) -> ALIRResponse:
        return ALIRResponse(
            request_id=request.request_id,
            provider_id=self.provider_id,
            status="UNAVAILABLE",
            output={},
            confidence=None,
            provenance={"model_id": self.provider_id,
                        "model_version": "unavailable",
                        "inference_id": str(uuid.uuid4())},
        )


class FoundationModelsProvider(_AppleStubProvider):
    def __init__(self):
        super().__init__(
            "foundation-models",
            "UNAVAILABLE_NO_HARDWARE: no Apple hardware on this VM")

    def capabilities(self):
        return ["generate", "structured-output", "tool-calling",
                "image-understanding"]


class CoreMLProvider(_AppleStubProvider):
    def __init__(self):
        super().__init__(
            "core-ml", "UNAVAILABLE_NO_HARDWARE: no Apple hardware on this VM")

    def capabilities(self):
        return ["specialized-inference"]


class VisionProvider(_AppleStubProvider):
    def __init__(self):
        super().__init__(
            "vision", "UNAVAILABLE_NO_HARDWARE: no Apple hardware on this VM")

    def capabilities(self):
        return ["image-recognition", "ocr"]


class SpeechProvider(_AppleStubProvider):
    def __init__(self):
        super().__init__(
            "speech", "UNAVAILABLE_NO_HARDWARE: no Apple hardware on this VM")

    def capabilities(self):
        return ["speech-processing"]


# ---------------------------------------------------------------------
# Deterministic provider: the only live provider on this VM.
# ---------------------------------------------------------------------

def _classify_execution(inp: dict) -> dict:
    """Deterministic classification of an execution outcome.

    Pure function of returncode / timed_out / stderr markers.
    """
    returncode = inp.get("returncode")
    timed_out = bool(inp.get("timed_out"))
    stderr = str(inp.get("stderr", ""))
    if timed_out:
        outcome = "TIMEOUT"
    elif returncode == 0:
        outcome = "SUCCESS"
    elif returncode in (-9, -11) or "MemoryError" in stderr \
            or "Killed" in stderr:
        outcome = "RESOURCE_EXHAUSTED"
    elif returncode is None:
        outcome = "UNKNOWN"
    else:
        outcome = "FAILED"
    return {"outcome": outcome, "label": "INFERRED",
            "basis": "returncode/timed_out/stderr markers only"}


def _summarize_run(inp: dict) -> dict:
    """Deterministic summary of a run from structured fields only."""
    executions = inp.get("executions", [])
    simulations = inp.get("simulations", [])
    total = len(executions)
    failed = sum(1 for e in executions
                 if e.get("returncode") not in (0,) or e.get("timed_out"))
    return {
        "executions": total,
        "executions_failed": failed,
        "simulations": len(simulations),
        "simulation_statuses": [s.get("status") for s in simulations],
        "label": "INFERRED",
        "basis": "counts computed from structured records only",
    }


_DETERMINISTIC_TASKS = {
    "classify-execution": _classify_execution,
    "summarize-run": _summarize_run,
}


class DeterministicProvider(ALIRProvider):
    provider_id = "deterministic"

    def available(self) -> bool:
        return True

    def capabilities(self) -> list[str]:
        return ["classify-execution", "summarize-run"]

    def generate(self, request: ALIRRequest) -> ALIRResponse:
        handler = _DETERMINISTIC_TASKS.get(request.task)
        if handler is None:
            return ALIRResponse(
                request_id=request.request_id,
                provider_id=self.provider_id,
                status="REFUSED",
                output={"reason": "deterministic provider cannot perform "
                                 f"task '{request.task}'; free-text "
                                 "generation is not available"},
                confidence=None,
                provenance={"model_id": "deterministic-rules",
                            "model_version": "1.0",
                            "inference_id": str(uuid.uuid4())},
            )
        output = handler(request.input)
        if request.output_schema:
            missing = [k for k in request.output_schema.get("required", [])
                       if k not in output]
            if missing:
                return ALIRResponse(
                    request_id=request.request_id,
                    provider_id=self.provider_id,
                    status="ERROR",
                    output={"reason": "output failed schema validation",
                            "missing": missing},
                    confidence=None,
                    provenance={"model_id": "deterministic-rules",
                                "model_version": "1.0",
                                "inference_id": str(uuid.uuid4())},
                )
        return ALIRResponse(
            request_id=request.request_id,
            provider_id=self.provider_id,
            status="OK",
            output=output,
            confidence=1.0,
            provenance={"model_id": "deterministic-rules",
                        "model_version": "1.0",
                        "inference_id": str(uuid.uuid4())},
        )


class ModelAvailabilityMonitor:
    """Per-provider availability with reasons (ALIR_SPEC section 4)."""

    def __init__(self, providers: list[ALIRProvider]):
        self.providers = {p.provider_id: p for p in providers}

    def report(self) -> dict:
        out = {}
        for pid, provider in self.providers.items():
            if provider.available():
                out[pid] = {"available": True, "reason": "AVAILABLE"}
            elif pid == "deterministic":
                out[pid] = {"available": False, "reason": "ERROR"}
            else:
                out[pid] = {"available": False,
                            "reason": "UNAVAILABLE_NO_HARDWARE"}
        return out


class ALIRClient:
    """Routes requests to providers and audits every inference call."""

    def __init__(self, audit=None, providers: list[ALIRProvider] | None = None):
        self.providers = providers or [
            DeterministicProvider(),
            FoundationModelsProvider(),
            CoreMLProvider(),
            VisionProvider(),
            SpeechProvider(),
        ]
        self._by_id = {p.provider_id: p for p in self.providers}
        self.monitor = ModelAvailabilityMonitor(self.providers)
        self.audit = audit

    def provider(self, provider_id: str) -> ALIRProvider | None:
        return self._by_id.get(provider_id)

    def availability(self) -> dict:
        return self.monitor.report()

    def generate(self, request: ALIRRequest, actor_id: str = "service:playos",
                 subject_id: str = "") -> ALIRResponse:
        provider = self._by_id.get(request.provider_id)
        if provider is None:
            response = ALIRResponse(
                request_id=request.request_id,
                provider_id=request.provider_id,
                status="ERROR",
                output={"reason": f"unknown provider: {request.provider_id}"},
                confidence=None,
                provenance={"model_id": "none", "model_version": "none",
                            "inference_id": str(uuid.uuid4())},
            )
        else:
            response = provider.generate(request)
        if self.audit is not None:
            rec = self.audit.append(
                "INFERENCE_RECORDED", actor_id=actor_id,
                subject_id=subject_id,
                evidence_reference=response.provenance["inference_id"],
                payload={
                    "request_id": request.request_id,
                    "inference_id": response.provenance["inference_id"],
                    "provider": response.provider_id,
                    "model_id": response.provenance["model_id"],
                    "model_version": response.provenance["model_version"],
                    "task": request.task,
                    "input_hash": _hash(request.input),
                    "output_hash": _hash(response.output),
                    "status": response.status,
                })
            response.audit_reference = rec["event_id"]
        return response
