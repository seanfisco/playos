"""Test executor: run a test command inside a sandbox and report.

The executor runs the given command (default: the sandbox's default
command) and derives a deterministic result from the exit code and
the captured output. It does not parse test frameworks by guessing:
it looks for the standard pytest summary markers and falls back to
exit-code-only reporting. ALIR is never consulted: test results are
deterministic evidence, not model output.
"""
from __future__ import annotations

import re

PYTEST_SUMMARY_RE = re.compile(r"(\d+) passed|(\d+) failed|(\d+) error", re.I)


class TestExecutor:
    def __init__(self, executor):
        self.executor = executor

    def run_tests(self, sandbox: dict, command=None, entrypoint=None,
                  actor_id: str = "agent:muse") -> dict:
        run = self.executor.execute(sandbox, command=command,
                                    entrypoint=entrypoint, actor_id=actor_id)
        passed = failed = errors = 0
        for match in PYTEST_SUMMARY_RE.finditer(run["stdout"] + "\n" + run["stderr"]):
            if match.group(1):
                passed += int(match.group(1))
            if match.group(2):
                failed += int(match.group(2))
            if match.group(3):
                errors += int(match.group(3))
        status = "PASSED" if run["returncode"] == 0 and not run["timed_out"] else "FAILED"
        return {
            "execution_id": run["execution_id"],
            "sandbox_id": sandbox["sandbox_id"],
            "status": status,
            "returncode": run["returncode"],
            "timed_out": run["timed_out"],
            "tests_passed": passed,
            "tests_failed": failed,
            "tests_error": errors,
            "stdout": run["stdout"],
            "stderr": run["stderr"],
        }
