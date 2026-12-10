"""Render Sandboxes executor for untrusted C++, Python and Java programs."""
from __future__ import annotations

import asyncio
import base64
import json
import os

from app.execution.sandbox import ExecutionResult, TestCaseResult
from app.execution.remote import RunnerUnavailable


class RenderSandboxExecutor:
    def __init__(self) -> None:
        self.image = os.environ.get("RENDER_SANDBOX_IMAGE", "").strip()
        self.plan = os.environ.get("RENDER_SANDBOX_PLAN", "1c-2g")
        self.runtime_timeout = int(os.environ.get("RENDER_SANDBOX_TIMEOUT_SECONDS", "60"))
        self.command_timeout = int(os.environ.get("RENDER_SANDBOX_COMMAND_TIMEOUT_SECONDS", "45"))

    def _client(self):
        if not self.image or not os.environ.get("RENDER_API_KEY") or not os.environ.get("RENDER_WORKSPACE_ID"):
            raise RunnerUnavailable("Render Sandbox is not configured")
        try:
            from render import RenderAsync
        except ImportError as exc:
            raise RunnerUnavailable("Render Sandbox SDK is unavailable") from exc
        return RenderAsync()

    async def ready(self) -> None:
        self._client()

    async def execute(self, language, code, test_cases, timeout_sec=3.0, is_leetcode_style=False):
        client = self._client()
        payload = {"language": language, "code": code, "test_cases": test_cases,
                   "timeout_sec": min(float(timeout_sec or 3.0), 3.0)}
        encoded = base64.b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode()
        command = f"printf '%s' {encoded} | base64 -d | python /opt/runner/cli.py"
        sandbox = None
        stdout = bytearray()
        try:
            sandbox = await client.sandboxes.create(
                image=self.image, plan=self.plan, timeout_seconds=self.runtime_timeout,
                idle_timeout_seconds=300, network_policy={"type": "deny-all"}, wait=True,
            )

            async def collect():
                async for event in client.sandboxes.exec(sandbox.id, command):
                    if getattr(event, "stream", "stdout") == "stdout":
                        stdout.extend(getattr(event, "data", "").encode())

            await asyncio.wait_for(collect(), timeout=self.command_timeout)
            if len(stdout) > 2_000_000:
                raise RunnerUnavailable("Render Sandbox response exceeded limit")
            result = json.loads(stdout.decode())
            result["results"] = [TestCaseResult(**item) for item in result["results"]]
            return ExecutionResult(**result)
        except RunnerUnavailable:
            raise
        except Exception as exc:
            raise RunnerUnavailable("Render Sandbox execution failed") from exc
        finally:
            if sandbox is not None:
                try:
                    await client.sandboxes.terminate(sandbox.id)
                except Exception:
                    pass
