"""Fail-closed client for the isolated runner; no host-execution fallback."""
import httpx

from app.execution.sandbox import ExecutionResult, TestCaseResult


class RunnerUnavailable(RuntimeError):
    pass


class RemoteExecutor:
    def __init__(self, socket_path="/run/runner/runner.sock"):
        self.socket_path = socket_path

    async def request(self, method, path, payload=None):
        try:
            transport = httpx.AsyncHTTPTransport(uds=self.socket_path, retries=0)
            async with httpx.AsyncClient(transport=transport, base_url="http://runner",
                                         timeout=httpx.Timeout(35, connect=2), trust_env=False) as client:
                async with client.stream(method, path, json=payload) as response:
                    if response.status_code != 200:
                        raise RunnerUnavailable("Isolated runner unavailable or busy")
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > 2_097_152:
                            raise RunnerUnavailable("Invalid runner response")
                    import json
                    return json.loads(body)
        except RunnerUnavailable:
            raise
        except Exception:
            raise RunnerUnavailable("Isolated runner unavailable") from None

    async def ready(self):
        response = await self.request("GET", "/ready")
        if response.get("ready") is not True:
            raise RunnerUnavailable("Isolation unavailable")

    async def execute(self, language, code, test_cases, timeout_sec=3.0, is_leetcode_style=False):
        response = await self.request("POST", "/execute", {
            "language": language, "code": code, "test_cases": test_cases,
            "timeout_sec": timeout_sec or 3.0,
        })
        try:
            response["results"] = [TestCaseResult(**item) for item in response["results"]]
            return ExecutionResult(**response)
        except (TypeError, KeyError):
            raise RunnerUnavailable("Invalid runner response") from None
