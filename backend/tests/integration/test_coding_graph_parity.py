"""Differential contract tests: real SQLAlchemy writes, deterministic services.

Each implementation receives its own temporary SQLite database. No live model,
compiler, ML download, application database, or provider credentials are needed.
"""
import builtins
from copy import deepcopy
from uuid import UUID

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles, deregister
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.analysis.coding_analyzer import CodingProblemAnalysis
from app.core.config import settings, Settings
from app.database.base import Base
from app.database.coding_models import CodingSubmission, CodingAttempt
from app.execution.sandbox import ExecutionResult, TestCaseResult as CaseResult
from app.generation.code_generator import GenerationResult
from app.routing.coding_router import CodingRouter, RoutingDecisionResult, CandidateEvaluation
from app.verification import engine


def normalized(value):
    if isinstance(value, dict):
        return {k: normalized(v) for k, v in value.items()
                if k not in {"id", "submission_id", "created_at", "updated_at"}}
    if isinstance(value, (list, tuple)):
        return [normalized(v) for v in value]
    if isinstance(value, UUID):
        return str(value)
    return value


@pytest.fixture
def sqlite_json():
    # PostgreSQL JSONB is represented as JSON only in these isolated tests.
    compiles(JSONB, "sqlite")(lambda type_, compiler, **kw: "JSON")
    yield
    deregister(JSONB)


async def exercise(monkeypatch, tmp_path, implementation, outcomes, options, via_api=False,
                   real_router=False):
    from app.api.v1 import coding

    db = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / (implementation + '.db')}")
    commits, calls = [], []

    async def rows(session):
        submissions = (await session.scalars(select(CodingSubmission))).all()
        attempts = (await session.scalars(select(CodingAttempt).order_by(CodingAttempt.attempt_number))).all()
        if attempts:
            assert all(a.submission_id == submissions[0].id for a in attempts)
        return normalized({"submissions": [s.to_dict() for s in submissions],
                           "attempts": [a.to_dict() for a in attempts]})

    class RecordingSession(AsyncSession):
        async def commit(self):
            await super().commit()
            commits.append(deepcopy(await rows(self)))

    sessions = async_sessionmaker(db, class_=RecordingSession, expire_on_commit=False)
    tables = [t for t in Base.metadata.sorted_tables if t.name.startswith("coding_")]
    async with db.begin() as connection:
        await connection.run_sync(lambda conn: Base.metadata.create_all(conn, tables=tables))

    monkeypatch.setattr(settings, "CODING_WORKFLOW_ENGINE", implementation)
    monkeypatch.setattr(engine, "AsyncSessionLocal", sessions)
    monkeypatch.setattr(coding, "AsyncSessionLocal", sessions)
    analysis = CodingProblemAnalysis(algorithm_family="arrays_strings", predicted_rating=1400,
                                    lower_bound=1000, upper_bound=1800)

    def analyze(**kwargs):
        calls.append(("analyze", deepcopy(kwargs)))
        return analysis.model_copy(deep=True)

    route_count = 0

    if real_router:
        from app.analysis.model_profiles import coding_profile_manager, DEFAULT_EMPIRICAL_CODING_PROFILES

        async def profiles():
            return deepcopy(list(DEFAULT_EMPIRICAL_CODING_PROFILES.values()))

        monkeypatch.setattr(coding_profile_manager, "get_all_profiles", profiles)

    async def route(**kwargs):
        nonlocal route_count
        calls.append(("route", deepcopy(kwargs)))
        route_count += 1
        if outcomes[route_count - 1] == "router_exception":
            raise RuntimeError("routing unavailable")
        if real_router:
            return await CodingRouter().select_model(**kwargs)
        model = kwargs["target_model"] if kwargs["routing_mode"] == "direct" else f"model-{route_count}"
        return RoutingDecisionResult(
            model, "mock", kwargs["routing_mode"], "fixture decision", {"quality": 0.5},
            candidate_rankings=[CandidateEvaluation(model, "mock", model, .8, .7, .75,
                                                    .01, .5, 100, .4, .6, rank=i)
                                for i in range(1, 6)],
        )

    async def generate(**kwargs):
        calls.append(("generate", deepcopy(kwargs)))
        if outcomes[route_count - 1] == "provider_error":
            raise RuntimeError("provider unavailable")
        return GenerationResult(f"print({route_count})", "explanation", "O(n)", "O(1)",
                                11, 7, 18, .012345, 100, kwargs["model_id"], "mock")

    async def execute(**kwargs):
        calls.append(("execute", deepcopy(kwargs)))
        status = outcomes[route_count - 1]
        if status == "sandbox_exception":
            raise RuntimeError("sandbox unavailable")
        passed = status == "accepted"
        cases = [CaseResult(i, passed, status, tc["input"], tc["expected"],
                            tc["expected"] if passed else "wrong", 25, None if passed else "error")
                 for i, tc in enumerate(kwargs["test_cases"])]
        return ExecutionResult(status, len(cases) if passed else 0, len(cases), cases,
                               "compiler output", "stdout", "stderr", "error", 25)

    monkeypatch.setattr(engine.coding_analyzer, "analyze", analyze)
    monkeypatch.setattr(engine.coding_router, "select_model", route)
    monkeypatch.setattr(engine.code_generator, "generate", generate)
    monkeypatch.setattr(engine.sandbox_executor, "execute", execute)
    args = dict(problem_id=None, title="Add numbers", statement="Add the input numbers.",
                test_cases=[{"input": str(i), "expected": str(i)} for i in range(4)],
                constraints="n <= 100", input_format="integers", output_format="sum")
    args.update(options)
    response = None
    error = None
    history = None
    try:
        if via_api:
            app = FastAPI()
            app.include_router(coding.router)
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                http_response = await client.post("/coding/submissions", json=args)
                assert http_response.status_code == 200
                response = http_response.json()
                detail = await client.get(f"/coding/submissions/{response['submission_id']}")
                listing = await client.get("/coding/submissions")
                assert detail.status_code == listing.status_code == 200
                history = normalized([detail.json(), listing.json()])
        else:
            response = await engine.verification_engine.execute_problem(**args)
    except RuntimeError as exc:
        error = (type(exc).__name__, str(exc))
    finally:
        async with sessions() as session:
            persisted = await rows(session)
        await db.dispose()
    return normalized(response), error, persisted, commits, calls, history


SCENARIOS = [
    pytest.param(["accepted"], {}, 1, "accepted", id="success"),
    pytest.param(["wrong_answer", "accepted"], {}, 2, "accepted", id="retry-success"),
    pytest.param(["wrong_answer"] * 3, {}, 3, "wrong_answer", id="attempt-limit"),
    pytest.param(["compilation_error", "accepted"], {}, 2, "accepted", id="compile-repair"),
    pytest.param(["runtime_error", "accepted"], {}, 2, "accepted", id="runtime-repair"),
    pytest.param(["time_limit_exceeded", "accepted"], {}, 2, "accepted", id="test-timeout"),
    pytest.param(["provider_error", "accepted"], {}, 1, "accepted", id="provider-retry"),
    pytest.param(["provider_error"] * 3, {}, 0, "wrong_answer", id="provider-exhausted"),
    pytest.param(["wrong_answer", "provider_error", "accepted"], {}, 2, "accepted", id="feedback-survives-provider-error"),
    pytest.param(["wrong_answer"], {"cost_budget_usd": .012345}, 1, "wrong_answer", id="cost-boundary"),
    pytest.param(["wrong_answer"], {"cost_budget_usd": .001}, 1, "wrong_answer", id="cost-overshoot"),
    pytest.param(["accepted"], {"cost_budget_usd": .001}, 1, "accepted", id="accepted-over-budget"),
    pytest.param([], {"cost_budget_usd": 0}, 0, "wrong_answer", id="zero-cost-budget"),
    pytest.param([], {"max_attempts": 0}, 0, "wrong_answer", id="zero-attempts"),
    pytest.param([], {"max_attempts": -1}, 0, "wrong_answer", id="negative-attempts"),
    pytest.param(["wrong_answer", "accepted"], {"latency_budget_ms": 1}, 2, "accepted", id="latency-not-deadline"),
    pytest.param(["accepted"], {"latency_budget_ms": 0}, 1, "accepted", id="zero-latency"),
    pytest.param(["wrong_answer", "accepted"], {"cost_budget_usd": None, "latency_budget_ms": None}, 2, "accepted", id="no-budgets"),
    pytest.param(["wrong_answer", "accepted"], {"routing_mode": "direct", "target_model": "pinned"}, 2, "accepted", id="direct-retry"),
    pytest.param(["wrong_answer"] * 20, {"max_attempts": 20, "cost_budget_usd": None}, 20, "wrong_answer", id="graph-step-limit"),
    pytest.param(["router_exception"], {}, 0, None, id="router-exception"),
    pytest.param(["sandbox_exception"], {}, 0, None, id="sandbox-exception"),
    pytest.param(["wrong_answer", "accepted"], {"language": "java", "is_leetcode_style": True}, 2, "accepted", id="language-wrapper"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("outcomes,options,count,status", SCENARIOS)
async def test_graph_matches_legacy(monkeypatch, tmp_path, sqlite_json, outcomes, options, count, status):
    pytest.importorskip("langgraph")
    old = await exercise(monkeypatch, tmp_path, "legacy", outcomes, options)
    new = await exercise(monkeypatch, tmp_path, "langgraph", outcomes, options)
    assert new == old
    response, error, persisted, commits, calls, _ = new
    assert len(persisted["attempts"]) == count
    if status is None:
        assert error is not None
        assert persisted["submissions"][0]["status"] == "running"
    else:
        assert error is None
        assert response["status"] == status
        assert response["total_attempts"] == count
        assert len(commits) == count + 2
        assert response["total_cost_usd"] == round(.012345 * count, 6)
        assert response["total_latency_ms"] == 125 * count
    if outcomes[:1] == ["provider_error"] and count:
        assert response["attempts"][0]["attempt_number"] == 2
    if outcomes[:1] == ["wrong_answer"] and count > 1:
        generations = [kwargs for kind, kwargs in calls if kind == "generate"]
        retry = generations[1]
        assert retry["statement"] == "Add the input numbers."
        assert retry["previous_code"] == "print(1)"
        assert "Wrong Answer on Test Case #0" in retry["failure_diagnostics"]
        assert "Input: 0" in retry["failure_diagnostics"]
        assert "Expected: 0" in retry["failure_diagnostics"]
        assert "Actual: wrong" in retry["failure_diagnostics"]
        routes = [kwargs for kind, kwargs in calls if kind == "route"]
        if options.get("cost_budget_usd", .05) is None:
            assert routes[1]["cost_budget_usd"] is None
        else:
            assert routes[1]["cost_budget_usd"] == pytest.approx(
                options.get("cost_budget_usd", .05) - .012345
            )
    if options.get("latency_budget_ms") == 1:
        routes = [kw for kind, kw in calls if kind == "route"]
        assert routes[1]["latency_budget_ms"] == -124


@pytest.mark.asyncio
async def test_api_response_and_history_parity(monkeypatch, tmp_path, sqlite_json):
    pytest.importorskip("langgraph")
    args = (["wrong_answer", "accepted"], {})
    old = await exercise(monkeypatch, tmp_path, "legacy", *args, via_api=True)
    new = await exercise(monkeypatch, tmp_path, "langgraph", *args, via_api=True)
    assert new == old


@pytest.mark.asyncio
async def test_legacy_does_not_import_graph(monkeypatch, tmp_path, sqlite_json):
    original_import = builtins.__import__

    def guarded_import(name, *args, **kwargs):
        if name.startswith("langgraph") or name == "app.verification.graph":
            raise AssertionError("legacy imported optional graph dependency")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    result = await exercise(monkeypatch, tmp_path, "legacy", ["accepted"], {})
    assert result[0]["status"] == "accepted"
    assert Settings.model_fields["CODING_WORKFLOW_ENGINE"].default == "legacy"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["intelligent", "lowest_cost", "direct", "baseline_strongest",
                                  "baseline_cheapest", "baseline_static"])
async def test_real_router_parity(monkeypatch, tmp_path, sqlite_json, mode):
    pytest.importorskip("langgraph")
    options = {"routing_mode": mode, "target_model": "gemini-1.5-flash", "max_attempts": 8,
               "cost_budget_usd": None}
    # Exhaust the profile list as well as exercising ordinary exclusions.
    outcomes = ["wrong_answer"] * 7 + ["accepted"]
    old = await exercise(monkeypatch, tmp_path, "legacy", outcomes, options, real_router=True)
    new = await exercise(monkeypatch, tmp_path, "langgraph", outcomes, options, real_router=True)
    assert new == old
    assert new[0]["status"] == "accepted"


@pytest.mark.asyncio
async def test_graph_state_retains_results_and_usage(monkeypatch, tmp_path, sqlite_json):
    pytest.importorskip("langgraph")
    from app.verification import graph

    captured = []
    original_result = graph.result

    def capture(run):
        captured.append(run)
        return original_result(run)

    monkeypatch.setattr(graph, "result", capture)
    await exercise(monkeypatch, tmp_path, "langgraph", ["provider_error", "wrong_answer", "accepted"], {})
    state = captured[0]
    assert state.statement == "Add the input numbers."
    assert len(state.attempts_data) == len(state.test_results) == 2
    assert [r.status for r in state.test_results] == ["wrong_answer", "accepted"]
    assert (state.prompt_tokens, state.completion_tokens, state.total_tokens) == (22, 14, 36)
    assert state.total_cost == .012345 * 2
    assert state.total_latency == 250
