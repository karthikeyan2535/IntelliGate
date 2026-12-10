"""Explicitly disabled execution backend for deployments without a runner.

This never executes submitted code.  It lets the model-routing API start while
returning a clear verification failure for coding requests.
"""
from app.execution.sandbox import ExecutionResult


class DisabledExecutor:
    async def ready(self) -> None:
        return None

    async def execute(self, language, code, test_cases, timeout_sec=3.0, is_leetcode_style=False):
        return ExecutionResult(
            status="execution_error",
            passed_count=0,
            total_count=len(test_cases or []),
            error_message="Code execution is disabled on this deployment; no code was run.",
        )
