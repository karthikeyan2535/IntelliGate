"""Measure orchestration overhead only, without provider, ML, or database I/O.

Run with the backend and optional graph dependencies installed. This deliberately
does not measure live request latency or provider quality. All service outputs
and IDs are deterministic, and every paired API result must match exactly.
"""
import asyncio
import json
import statistics
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.analysis.coding_analyzer import CodingProblemAnalysis
from app.core.config import settings
from app.execution.sandbox import ExecutionResult
from app.generation.code_generator import GenerationResult
from app.routing.coding_router import RoutingDecisionResult
from app.verification import engine
from app.verification import graph  # Warm import/compilation outside the timing.


class Session:
    """No-I/O stand-in; database parity is covered by integration tests."""

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    def add(self, row):
        pass

    async def commit(self):
        pass

    async def refresh(self, row):
        row.id = UUID(int=1)

    async def execute(self, statement):
        return SimpleNamespace(scalar_one=lambda: SimpleNamespace())


async def compare(outcomes, options, repetitions=100):
    samples = {"legacy": [], "langgraph": []}
    analysis = CodingProblemAnalysis(predicted_rating=1400, lower_bound=1000, upper_bound=1800)
    route = RoutingDecisionResult("fixture-model", "fixture", "intelligent", "fixture", {})
    generation = GenerationResult("print(1)", "fixture", "O(1)", "O(1)", 10, 5, 15,
                                  .01, 100, "fixture-model", "fixture")
    execution_index = 0

    async def select_model(**kwargs):
        return route

    async def generate(**kwargs):
        return generation

    async def execute(**kwargs):
        nonlocal execution_index
        status = outcomes[execution_index]
        execution_index += 1
        return ExecutionResult(status, int(status == "accepted"), 1, peak_latency_ms=25)

    with (
        patch.object(engine, "AsyncSessionLocal", Session),
        patch.object(engine.coding_analyzer, "analyze", lambda **kwargs: analysis),
        patch.object(engine.coding_router, "select_model", select_model),
        patch.object(engine.code_generator, "generate", generate),
        patch.object(engine.sandbox_executor, "execute", execute),
    ):
        for iteration in range(repetitions + 5):
            results = {}
            # Alternate order to reduce systematic warmup/order effects.
            order = ("legacy", "langgraph") if iteration % 2 else ("langgraph", "legacy")
            for implementation in order:
                execution_index = 0
                with patch.object(settings, "CODING_WORKFLOW_ENGINE", implementation):
                    start = time.perf_counter_ns()
                    results[implementation] = await engine.verification_engine.execute_problem(
                        problem_id=None, title="Sum", statement="Sum the numbers.",
                        test_cases=[{"input": "1", "expected": "1"}], **options,
                    )
                    elapsed_ms = (time.perf_counter_ns() - start) / 1_000_000
                if iteration >= 5:
                    samples[implementation].append(elapsed_ms)
            assert results["legacy"] == results["langgraph"], "Workflow results differ"
    return {
        implementation: {
            "median_ms": round(statistics.median(values), 3),
            "p95_ms": round(sorted(values)[int(.95 * (len(values) - 1))], 3),
        }
        for implementation, values in samples.items()
    }


async def main():
    cases = {
        "first_attempt_success": (["accepted"], {}),
        "retry_success": (["wrong_answer", "accepted"], {}),
        "attempt_limit": (["wrong_answer"] * 3, {}),
        "cost_limit": (["wrong_answer"], {"cost_budget_usd": .01}),
    }
    report = {"repetitions_per_workflow_per_case": 100, "warmups": 5,
              "measurement": "orchestration only; mocked ML, provider, execution, database",
              "cases": {}}
    for name, (outcomes, options) in cases.items():
        report["cases"][name] = await compare(outcomes, options)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
