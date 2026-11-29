"""Regression runner: run a named list of test cases in order.

Each case is {"name": str, "command": [argv]} (or an entrypoint).
Cases run sequentially in the same sandbox. Policy:
- "continue-on-failure" (default): run every case, report each.
- "stop-on-failure": stop after the first failing case.

The summary (total / passed / failed / stopped_early) is
deterministic evidence; it is recorded in the audit log by the
caller, not here.
"""
from __future__ import annotations


class RegressionRunner:
    def __init__(self, test_executor):
        self.test_executor = test_executor

    def run_suite(self, sandbox: dict, cases: list[dict],
                  policy: str = "continue-on-failure",
                  actor_id: str = "agent:muse") -> dict:
        if policy not in ("continue-on-failure", "stop-on-failure"):
            raise ValueError(f"unknown policy: {policy}")
        results = []
        stopped_early = False
        for case in cases:
            result = self.test_executor.run_tests(
                sandbox,
                command=case.get("command"),
                entrypoint=case.get("entrypoint"),
                actor_id=actor_id)
            result["case_name"] = case.get("name", "unnamed")
            results.append(result)
            if result["status"] != "PASSED" and policy == "stop-on-failure":
                stopped_early = True
                break
        passed = sum(1 for r in results if r["status"] == "PASSED")
        return {
            "sandbox_id": sandbox["sandbox_id"],
            "policy": policy,
            "total": len(cases),
            "ran": len(results),
            "passed": passed,
            "failed": len(results) - passed,
            "stopped_early": stopped_early,
            "results": results,
        }
