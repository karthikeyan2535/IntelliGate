"""Single-process production release with core coding routes only."""
import asyncio
import json
import os
import time
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import asdict
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field
from starlette.responses import JSONResponse
from sqlalchemy import text, update

from app.api.v1 import coding
from app.core.config import settings
from app.database.base import engine, AsyncSessionLocal
from app.database.coding_models import CodingSubmission
from app.execution.remote import RemoteExecutor, RunnerUnavailable
from app.verification import engine as workflow


class PrivateBoundary:
    """Bound memory, rate and in-flight work before routing.

    Must run with one Uvicorn worker; Compose fixes that explicitly. No queue.
    """
    def __init__(self, app, requests_per_minute=60, concurrency=1):
        self.app = app
        self.rate, self.capacity = requests_per_minute, concurrency
        self.recent = {}
        self.active = 0

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        health = scope["path"] in {"/health", "/ready", "/api/health", "/api/ready"}
        client = (scope.get("client") or ("unknown", 0))[0]
        now = time.monotonic()
        recent = self.recent.setdefault(client, deque())
        while recent and recent[0] <= now - 60:
            recent.popleft()
        if len(self.recent) > 2048:
            self.recent = {key: value for key, value in self.recent.items() if value}
        if not health:
            if len(recent) >= self.rate or self.active >= self.capacity:
                return await JSONResponse({"detail": "Busy or rate limit reached; retry later"}, 429,
                                          headers={"Retry-After": "10"})(scope, receive, send)
            recent.append(now)
            self.active += 1
        try:
            body = bytearray()
            async with asyncio.timeout(10):
                while True:
                    message = await receive()
                    if message["type"] == "http.disconnect":
                        return
                    body.extend(message.get("body", b""))
                    if len(body) > 1_048_576:
                        return await JSONResponse({"detail": "Request too large"}, 413)(scope, receive, send)
                    if not message.get("more_body", False):
                        break
            delivered = False

            async def replay():
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {"type": "http.request", "body": bytes(body), "more_body": False}
                return await receive()

            await self.app(scope, replay, send)
        except TimeoutError:
            await JSONResponse({"detail": "Request body timed out"}, 408)(scope, receive, send)
        except Exception:
            await JSONResponse({"detail": "Service unavailable; retry later"}, 503)(scope, receive, send)
        finally:
            if not health:
                self.active -= 1


class VerifyRequest(BaseModel):
    language: Literal["python", "cpp", "java"] = "python"
    code: str = Field(min_length=1, max_length=100000)
    test_cases: list[coding.ManualTestCase] = Field(min_length=1, max_length=25)


async def database_ready():
    if not os.environ.get("DATABASE_URL"):
        return
    async with AsyncSessionLocal() as session:
        version = (await session.execute(text("SELECT version_num FROM alembic_version"))).scalar_one()
        if version != "001_core":
            raise RuntimeError("Database migration required")
        await session.execute(text("SELECT id FROM coding_submissions LIMIT 1"))


def create_private_app(runner=None, validate_startup=True):
    if runner is not None:
        isolated = runner
    elif os.environ.get("EXECUTION_BACKEND", "render_sandbox") == "render_sandbox":
        from app.execution.render_sandbox import RenderSandboxExecutor
        isolated = RenderSandboxExecutor()
    elif os.environ.get("EXECUTION_BACKEND") == "disabled":
        from app.execution.disabled import DisabledExecutor
        isolated = DisabledExecutor()
    elif os.environ.get("EXECUTION_BACKEND") == "piston":
        from app.execution.piston import PistonExecutor
        isolated = PistonExecutor()
    elif os.environ.get("EXECUTION_BACKEND") == "jdoodle":
        from app.execution.jdoodle import JDoodleExecutor
        isolated = JDoodleExecutor()
    else:
        isolated = RemoteExecutor()
    enabled = {item.strip() for item in os.environ.get("ENABLED_MODELS", "").split(",") if item.strip()}
    stateless = not bool(os.environ.get("DATABASE_URL"))
    if validate_startup and not enabled:
        raise RuntimeError("Set ENABLED_MODELS to configured coding model IDs")

    @asynccontextmanager
    async def lifespan(app):
        if validate_startup:
            if settings.CODING_WORKFLOW_ENGINE != "legacy":
                raise RuntimeError("Private release requires legacy workflow")
            if not stateless:
                await database_ready()
            await isolated.ready()
            from app.analysis.ml_difficulty.predictor import difficulty_predictor
            from app.analysis.ml_difficulty.semantic_embedder import semantic_embedder
            if not difficulty_predictor._ensure_loaded() or semantic_embedder._get_model() is None:
                raise RuntimeError("Trained difficulty models unavailable; refusing fallback")
            from app.providers.registry import provider_registry
            provider_registry.ensure_initialized()
            from app.analysis.model_profiles import DEFAULT_EMPIRICAL_CODING_PROFILES
            providers = provider_registry.all_providers()
            if any(model not in DEFAULT_EMPIRICAL_CODING_PROFILES or
                   DEFAULT_EMPIRICAL_CODING_PROFILES[model]["provider_name"] not in providers
                   for model in enabled):
                raise RuntimeError("ENABLED_MODELS includes a model without a configured provider")
            if any((provider := providers[DEFAULT_EMPIRICAL_CODING_PROFILES[model]["provider_name"]])
                   and ((hasattr(provider, "_resolve_model") and provider._resolve_model(model) != model)
                        or (hasattr(provider, "_model_url_part") and provider._model_url_part(model) != model))
                   for model in enabled):
                raise RuntimeError("Enabled model would be silently substituted by its provider adapter")
            # Interrupted requests are never automatically replayed or charged again.
            if not stateless:
                async with AsyncSessionLocal() as session:
                    await session.execute(update(CodingSubmission).where(CodingSubmission.status == "running")
                                          .values(status="interrupted"))
                    await session.commit()
        previous = workflow.sandbox_executor
        from app.analysis.model_profiles import coding_profile_manager
        original_profiles = coding_profile_manager.get_all_profiles

        async def active_profiles():
            profiles = await original_profiles()
            return [profile for profile in profiles if profile["model_id"] in enabled] if enabled else profiles

        workflow.sandbox_executor = isolated
        coding_profile_manager.get_all_profiles = active_profiles
        try:
            yield
        finally:
            workflow.sandbox_executor = previous
            coding_profile_manager.get_all_profiles = original_profiles
            await engine.dispose()

    app = FastAPI(title="IntelliGate Private", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    raw_origins = os.environ.get("CORS_ORIGINS", "")
    try:
        parsed_origins = json.loads(raw_origins) if raw_origins.lstrip().startswith("[") else raw_origins.split(",")
    except json.JSONDecodeError:
        parsed_origins = raw_origins.split(",")
    origins = [item.strip() for item in parsed_origins if isinstance(item, str) and item.strip()]
    if origins:
        app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=False,
                           allow_methods=["GET", "POST"], allow_headers=["Content-Type"])
    app.add_middleware(PrivateBoundary,
                       requests_per_minute=int(os.environ.get("REQUESTS_PER_MINUTE", "60")), concurrency=1)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        # Do not echo submitted code, input values, or configuration.
        return JSONResponse({"detail": [{"loc": e["loc"], "msg": e["msg"]} for e in exc.errors()]}, 422)

    @app.exception_handler(Exception)
    async def unavailable(request, exc):
        return JSONResponse({"detail": "Service unavailable; inspect readiness and retry later"}, 503)

    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        return JSONResponse({"detail": "Request failed" if exc.status_code >= 500 else exc.detail}, exc.status_code)

    @app.get("/health")
    @app.get("/api/health")
    async def health():
        return {"status": "ok"}

    @app.get("/ready")
    @app.get("/api/ready")
    async def ready():
        try:
            await isolated.ready()
            return {"status": "ready"}
        except Exception:
            return JSONResponse({"detail": "Required service unavailable"}, 503)

    @app.post("/api/v1/coding/submissions")
    async def submit(req: coding.SubmitProblemRequest):
        if stateless:
            raise HTTPException(503, "Submission persistence is disabled in stateless mode")
        # Check before any provider spend. No local fallback if this fails.
        await isolated.ready()
        if req.routing_mode.startswith("baseline_"):
            raise HTTPException(422, "Benchmark modes are disabled")
        if req.routing_mode == "direct" and req.target_model not in enabled:
            raise HTTPException(422, "Model is not enabled")
        return await coding.submit_problem(req)

    @app.post("/api/v1/coding/verify")
    async def verify(req: VerifyRequest):
        await isolated.ready()
        result = await isolated.execute(req.language, req.code,
                                        [case.model_dump() for case in req.test_cases], timeout_sec=3)
        return asdict(result)

    app.add_api_route("/api/v1/coding/difficulty/predict", coding.predict_difficulty_endpoint, methods=["POST"])
    if not stateless:
        app.add_api_route("/api/v1/coding/problems/import", coding.import_problem, methods=["POST"])
        app.add_api_route("/api/v1/coding/submissions", coding.list_submissions, methods=["GET"])
        app.add_api_route("/api/v1/coding/submissions/{submission_id}", coding.get_submission, methods=["GET"])
    return app


# --factory prevents module import from silently starting an unsecured app.
