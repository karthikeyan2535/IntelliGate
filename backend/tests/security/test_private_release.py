"""Private API security boundary and fail-closed runner behavior."""
from dataclasses import asdict
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient

from app.execution.remote import RemoteExecutor, RunnerUnavailable
from app.execution.sandbox import ExecutionResult
from app.private_main import create_private_app


@pytest.mark.asyncio
async def test_core_routes_are_public_and_unused_routes_are_absent():
    runner = AsyncMock()
    app = create_private_app(runner=runner, validate_startup=False)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/health")).status_code == 200
        assert (await client.get("/api/v1/coding/benchmarks/run")).status_code == 404


@pytest.mark.asyncio
async def test_verify_uses_runner_and_refuses_when_down():
    runner = AsyncMock()
    runner.execute.return_value = ExecutionResult("accepted", 1, 1)
    app = create_private_app(runner=runner, validate_startup=False)
    payload = {"language": "python", "code": "print(1)",
               "test_cases": [{"input": "", "expected": "1"}]}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/v1/coding/verify", json=payload)
        assert response.status_code == 200
        assert response.json()["status"] == "accepted"
        runner.execute.assert_awaited_once()
        runner.ready.side_effect = RunnerUnavailable("down")
        response = await client.post("/api/v1/coding/verify", json=payload)
        assert response.status_code == 503
        assert "down" not in response.text


@pytest.mark.asyncio
async def test_remote_runner_has_no_local_fallback():
    runner = RemoteExecutor("/this/socket/does/not/exist")
    with pytest.raises(RunnerUnavailable):
        await runner.execute("python", "print(1)", [{"input": "", "expected": "1"}])


@pytest.mark.asyncio
async def test_request_bounds_and_rate_limit(monkeypatch):
    monkeypatch.setenv("REQUESTS_PER_MINUTE", "1")
    app = create_private_app(runner=AsyncMock(), validate_startup=False)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/v1/coding/verify", json={"code": "x" * 100001,
                                "test_cases": [{"input": "", "expected": ""}]})
        assert response.status_code == 422
        assert "x" * 100 not in response.text
        response = await client.post("/api/v1/coding/verify", json={"code": "print(1)"})
        assert response.status_code == 429
