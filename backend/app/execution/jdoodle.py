"""JDoodle hosted compiler API executor."""
from __future__ import annotations

import os
import time

import httpx

from app.execution.remote import RunnerUnavailable
from app.execution.sandbox import ExecutionResult, TestCaseResult


class JDoodleExecutor:
    _LANGUAGES = {"python": "python3", "py": "python3", "cpp": "cpp17", "c++": "cpp17", "java": "java"}

    def __init__(self) -> None:
        self.client_id = os.environ.get("JDOODLE_CLIENT_ID", "").strip()
        self.client_secret = os.environ.get("JDOODLE_CLIENT_SECRET", "").strip()
        self.url = os.environ.get("JDOODLE_URL", "https://api.jdoodle.com/v1/execute").strip()
        self.versions = {key: os.environ.get(f"JDOODLE_{key.upper()}_VERSION_INDEX", "0") for key in ("python", "cpp", "java")}

    async def ready(self) -> None:
        if not self.client_id or not self.client_secret:
            raise RunnerUnavailable("JDoodle credentials are not configured")

    async def execute(self, language, code, test_cases, timeout_sec=3.0, is_leetcode_style=False):
        lang = self._LANGUAGES.get(str(language).lower())
        if not lang or not self.client_id or not self.client_secret:
            raise RunnerUnavailable("JDoodle is not configured for this language")
        results = []
        total_ms = 0
        compile_output = None
        for index, test in enumerate(test_cases or []):
            started = time.perf_counter()
            payload = {"clientId": self.client_id, "clientSecret": self.client_secret,
                       "script": code, "language": lang, "versionIndex": self.versions["python" if lang == "python3" else "cpp" if lang == "cpp17" else "java"],
                       "stdin": str(test.get("input", ""))}
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(max(float(timeout_sec or 3.0) + 10, 15), connect=5), trust_env=False) as client:
                    response = await client.post(self.url, json=payload)
                body = response.json()
                if response.status_code != 200 or body.get("error"):
                    raise RunnerUnavailable(body.get("error") or "JDoodle execution request failed")
            except RunnerUnavailable:
                raise
            except Exception as exc:
                raise RunnerUnavailable("JDoodle runner is unavailable") from exc
            elapsed = int((time.perf_counter() - started) * 1000)
            output = str(body.get("output", ""))
            expected = str(test.get("expected", ""))
            status = "accepted" if output.strip() == expected.strip() else "wrong_answer"
            if body.get("statusCode") not in (None, 200):
                status = "runtime_error"
            results.append(TestCaseResult(index, status == "accepted", status, str(test.get("input", "")), expected, output, elapsed, None))
            total_ms += elapsed
        passed = sum(item.passed for item in results)
        return ExecutionResult(status="accepted" if results and passed == len(results) else (results[0].status if results else "execution_error"), passed_count=passed, total_count=len(results), results=results, compilation_output=compile_output, peak_latency_ms=total_ms)
