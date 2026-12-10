"""Piston HTTP executor; code runs outside the Render web service."""
from __future__ import annotations

import os
import time

import httpx

from app.execution.remote import RunnerUnavailable
from app.execution.sandbox import ExecutionResult, TestCaseResult


class PistonExecutor:
    _LANGUAGES = {"python": "python", "py": "python", "cpp": "cpp", "c++": "cpp", "java": "java"}

    def __init__(self) -> None:
        self.base_url = os.environ.get("PISTON_URL", "").rstrip("/")
        self.api_key = os.environ.get("PISTON_API_KEY", "").strip()
        self.versions = {
            "python": os.environ.get("PISTON_PYTHON_VERSION", "3.10.12"),
            "cpp": os.environ.get("PISTON_CPP_VERSION", "10.2.0"),
            "java": os.environ.get("PISTON_JAVA_VERSION", "15.0.2"),
        }

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}

    async def ready(self) -> None:
        if not self.base_url:
            raise RunnerUnavailable("Piston URL is not configured")
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(8, connect=3), trust_env=False) as client:
                response = await client.get(f"{self.base_url}/api/v2/runtimes", headers=self._headers())
                if response.status_code != 200:
                    raise RunnerUnavailable("Piston runner is unavailable")
        except RunnerUnavailable:
            raise
        except Exception as exc:
            raise RunnerUnavailable("Piston runner is unavailable") from exc

    async def execute(self, language, code, test_cases, timeout_sec=3.0, is_leetcode_style=False):
        lang = self._LANGUAGES.get(str(language).lower())
        if not self.base_url or not lang:
            raise RunnerUnavailable("Piston runner is not configured for this language")
        results = []
        total_ms = 0
        compile_output = None
        for index, test in enumerate(test_cases or []):
            started = time.perf_counter()
            payload = {
                "language": lang,
                "version": self.versions[lang],
                "files": [{"name": "Main.cpp" if lang == "cpp" else ("Main.java" if lang == "java" else "main.py"), "content": code}],
                "stdin": str(test.get("input", "")),
                "run_timeout": max(100, int(float(timeout_sec or 3.0) * 1000)),
                "compile_timeout": 10000,
                "run_memory_limit": 256 * 1024 * 1024,
            }
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(20, connect=3), trust_env=False) as client:
                    response = await client.post(f"{self.base_url}/api/v2/execute", json=payload, headers=self._headers())
                if response.status_code != 200:
                    raise RunnerUnavailable("Piston execution request failed")
                body = response.json()
            except RunnerUnavailable:
                raise
            except Exception as exc:
                raise RunnerUnavailable("Piston runner is unavailable") from exc
            elapsed = int((time.perf_counter() - started) * 1000)
            compile_data = body.get("compile") or {}
            run_data = body.get("run") or {}
            compile_output = compile_data.get("stderr") or compile_data.get("output") or compile_output
            actual = (run_data.get("stdout") or "").strip()
            expected = str(test.get("expected", "")).strip()
            run_code = int(run_data.get("code", 0))
            signal = run_data.get("signal")
            status = "accepted" if run_code == 0 and not signal and actual == expected else ("compilation_error" if compile_data.get("code") else ("runtime_error" if run_code != 0 or signal else "wrong_answer"))
            results.append(TestCaseResult(index, status == "accepted", status, str(test.get("input", "")), expected, actual, elapsed, run_data.get("stderr")))
            total_ms += elapsed
        passed = sum(result.passed for result in results)
        status = "accepted" if results and passed == len(results) else (results[0].status if results else "execution_error")
        return ExecutionResult(status=status, passed_count=passed, total_count=len(results), results=results, compilation_output=compile_output, peak_latency_ms=total_ms)
