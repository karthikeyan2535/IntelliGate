"""Optional sequential graph for the legacy verification contract.

RunData belongs to one invocation only. Nodes update it sequentially; there are
no parallel edges, reducers, checkpointers, or automatic node retries. Existing
services and transaction boundaries intentionally match the legacy loop.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from sqlalchemy import select

from app.database.coding_models import CodingSubmission, CodingAttempt
from app.execution.sandbox import ExecutionResult
from app.generation.code_generator import GenerationResult
from app.analysis.coding_analyzer import CodingProblemAnalysis
from app.routing.coding_router import RoutingDecisionResult
from app.verification import engine as services


@dataclass
class RunData:
    problem_id: str | None
    title: str
    statement: str
    test_cases: list[dict[str, str]]
    language: str = "python"
    routing_mode: str = "intelligent"
    target_model: str | None = None
    max_attempts: int = 3
    cost_budget_usd: float | None = 0.05
    latency_budget_ms: int | None = 30000
    constraints: str | None = ""
    input_format: str | None = ""
    output_format: str | None = ""
    is_leetcode_style: bool = False
    trace_stages: list[dict[str, Any]] = field(default_factory=list)
    analysis: CodingProblemAnalysis | None = None
    submission_id: UUID | None = None
    total_cost: float = 0.0
    total_latency: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    attempts_data: list[dict[str, Any]] = field(default_factory=list)
    test_results: list[ExecutionResult] = field(default_factory=list)
    excluded_models: list[str] = field(default_factory=list)
    final_status: str = "wrong_answer"
    final_solution_code: str | None = None
    initial_model: str | None = None
    current_code: str | None = None
    failure_feedback: str | None = None
    attempt_num: int = 1
    routing_res: RoutingDecisionResult | None = None
    gen_res: GenerationResult | None = None
    exec_res: ExecutionResult | None = None
    attempt_passed: bool = False
    next_stage: str = "select_model"


class WorkflowState(TypedDict):
    run: RunData


async def analyze(state: WorkflowState) -> WorkflowState:
    s = state['run']
    s.analysis = services.coding_analyzer.analyze(
        title=s.title,
        statement=s.statement,
        constraints=s.constraints,
        input_format=s.input_format,
        output_format=s.output_format,
    )
    s.trace_stages.append({
        'stage': 'problem_analysis',
        'status': 'completed',
        'details': f"Classified task as '{s.analysis.task_type}' in domain '{s.analysis.algorithm_family}'. ML-Predicted Codeforces difficulty: {s.analysis.predicted_rating} [{s.analysis.lower_bound} - {s.analysis.upper_bound}] ({s.analysis.prediction_method}).",
        'metadata': s.analysis.model_dump(),
    })
    return {'run': s}


async def create_submission(state: WorkflowState) -> WorkflowState:
    s = state['run']
    submission = CodingSubmission(
        problem_id=s.problem_id if s.problem_id else None,
        language=s.language,
        routing_mode=s.routing_mode,
        target_model=s.target_model,
        max_attempts=s.max_attempts,
        cost_budget_usd=s.cost_budget_usd,
        latency_budget_ms=s.latency_budget_ms,
        status='running',
        total_test_cases=len(s.test_cases),
    )
    async with services.AsyncSessionLocal() as session:
        session.add(submission)
        await session.commit()
        await session.refresh(submission)
        s.submission_id = submission.id
    return {'run': s}


async def check_limits(state: WorkflowState) -> WorkflowState:
    s = state['run']
    if s.attempt_num > s.max_attempts:
        s.next_stage = 'finalize'
        return {'run': s}
    if s.cost_budget_usd is not None and s.total_cost >= s.cost_budget_usd:
        s.trace_stages.append({
            'stage': f'attempt_{s.attempt_num}_halted',
            'status': 'stopped',
            'details': f'Stopping condition reached: Cumulative inference cost ${s.total_cost:.5f} reached budget ${s.cost_budget_usd:.5f}.',
        })
        s.next_stage = 'finalize'
        return {'run': s}
    s.next_stage = 'select_model'
    return {'run': s}


async def select_model(state: WorkflowState) -> WorkflowState:
    s = state['run']
    assert s.analysis is not None
    s.routing_res = await services.coding_router.select_model(
        algorithm_category=s.analysis.algorithm_family,
        difficulty=s.analysis.difficulty,
        routing_mode=s.routing_mode,
        target_model=s.target_model,
        cost_budget_usd=s.cost_budget_usd - s.total_cost if s.cost_budget_usd else None,
        latency_budget_ms=s.latency_budget_ms - s.total_latency if s.latency_budget_ms else None,
        excluded_models=s.excluded_models,
        predicted_rating=s.analysis.predicted_rating,
        lower_bound=s.analysis.lower_bound,
        upper_bound=s.analysis.upper_bound,
    )
    if s.attempt_num == 1:
        s.initial_model = s.routing_res.selected_model
    s.trace_stages.append({
        'stage': f'attempt_{s.attempt_num}_routing',
        'status': 'completed',
        'model': s.routing_res.selected_model,
        'provider': s.routing_res.provider_name,
        'reason': s.routing_res.decision_reason,
        'applied_weights': s.routing_res.applied_weights,
        'rankings': [{
            'rank': c.rank,
            'model_id': c.model_id,
            'quality': c.category_quality,
            'cost': c.cost_usd,
            'latency': c.latency_ms,
            'utility': c.utility_score,
        } for c in s.routing_res.candidate_rankings[:4]],
    })
    return {'run': s}


async def generate(state: WorkflowState) -> WorkflowState:
    s = state['run']
    assert s.routing_res is not None
    try:
        s.gen_res = await services.code_generator.generate(
            model_id=s.routing_res.selected_model,
            provider_name=s.routing_res.provider_name,
            language=s.language,
            title=s.title,
            statement=s.statement,
            constraints=s.constraints,
            input_format=s.input_format,
            output_format=s.output_format,
            sample_cases=s.test_cases[:3],
            previous_code=s.current_code,
            failure_diagnostics=s.failure_feedback,
            is_leetcode_style=s.is_leetcode_style,
        )
    except Exception as gen_err:
        s.trace_stages.append({
            'stage': f'attempt_{s.attempt_num}_generation_error',
            'status': 'provider_error',
            'details': f'Provider error from {s.routing_res.selected_model}: {str(gen_err)}. Escalating to next candidate.',
        })
        s.excluded_models.append(s.routing_res.selected_model)
        s.next_stage = 'advance'
        return {'run': s}
    s.current_code = s.gen_res.code
    s.total_cost += s.gen_res.cost_usd
    s.total_latency += s.gen_res.latency_ms
    s.prompt_tokens += s.gen_res.prompt_tokens
    s.completion_tokens += s.gen_res.completion_tokens
    s.total_tokens += s.gen_res.total_tokens
    s.next_stage = 'run_tests'
    return {'run': s}


async def run_tests(state: WorkflowState) -> WorkflowState:
    s = state['run']
    assert s.gen_res is not None
    s.exec_res = await services.sandbox_executor.execute(
        language=s.language,
        code=s.current_code,
        test_cases=s.test_cases,
        timeout_sec=3.0,
        is_leetcode_style=s.is_leetcode_style,
    )
    s.total_latency += s.exec_res.peak_latency_ms
    s.attempt_passed = s.exec_res.status == 'accepted'
    s.test_results.append(s.exec_res)
    return {'run': s}


async def record_attempt(state: WorkflowState) -> WorkflowState:
    s = state['run']
    assert s.routing_res is not None and s.gen_res is not None and s.exec_res is not None
    attempt_dict = {
        'attempt_number': s.attempt_num,
        'model_id': s.routing_res.selected_model,
        'provider_name': s.routing_res.provider_name,
        'routing_reason': s.routing_res.decision_reason,
        'generated_code': s.current_code,
        'algorithm_explanation': s.gen_res.explanation,
        'complexity_estimate': f'{s.gen_res.time_complexity} time, {s.gen_res.space_complexity} space',
        'execution_status': s.exec_res.status,
        'passed_tests': s.exec_res.passed_count,
        'total_tests': s.exec_res.total_count,
        'compiler_output': s.exec_res.compilation_output,
        'runtime_stdout': s.exec_res.runtime_stdout,
        'runtime_stderr': s.exec_res.runtime_stderr,
        'error_message': s.exec_res.error_message,
        'prompt_tokens': s.gen_res.prompt_tokens,
        'completion_tokens': s.gen_res.completion_tokens,
        'cost_usd': s.gen_res.cost_usd,
        'latency_ms': s.gen_res.latency_ms + s.exec_res.peak_latency_ms,
        'failed_cases': [{
            'case': r.test_case_index,
            'status': r.status,
            'input': r.input_data,
            'expected': r.expected_output,
            'actual': r.actual_output,
            'error': r.error_message,
        } for r in s.exec_res.results if not r.passed],
    }
    s.attempts_data.append(attempt_dict)
    async with services.AsyncSessionLocal() as session:
        attempt_db = CodingAttempt(
            submission_id=s.submission_id,
            attempt_number=s.attempt_num,
            model_id=s.routing_res.selected_model,
            provider_name=s.routing_res.provider_name,
            routing_reason=s.routing_res.decision_reason,
            generated_code=s.current_code,
            algorithm_explanation=s.gen_res.explanation,
            complexity_estimate=attempt_dict['complexity_estimate'],
            execution_status=s.exec_res.status,
            passed_tests=s.exec_res.passed_count,
            total_tests=s.exec_res.total_count,
            compiler_output=s.exec_res.compilation_output,
            runtime_stdout=s.exec_res.runtime_stdout,
            runtime_stderr=s.exec_res.runtime_stderr,
            error_message=s.exec_res.error_message,
            failed_cases_json=attempt_dict['failed_cases'],
            prompt_tokens=s.gen_res.prompt_tokens,
            completion_tokens=s.gen_res.completion_tokens,
            total_tokens=s.gen_res.total_tokens,
            cost_usd=s.gen_res.cost_usd,
            latency_ms=attempt_dict['latency_ms'],
        )
        session.add(attempt_db)
        await session.commit()
    s.trace_stages.append({
        'stage': f'attempt_{s.attempt_num}_verification',
        'status': s.exec_res.status,
        'passed_tests': f'{s.exec_res.passed_count}/{s.exec_res.total_count}',
        'latency_ms': attempt_dict['latency_ms'],
        'cost_usd': s.gen_res.cost_usd,
    })
    return {'run': s}


async def decide(state: WorkflowState) -> WorkflowState:
    s = state['run']
    assert s.exec_res is not None and s.routing_res is not None
    if s.attempt_passed:
        s.final_status = 'accepted'
        s.final_solution_code = s.current_code
        s.trace_stages.append({
            'stage': 'solution_verified',
            'status': 'accepted',
            'details': f'Solution verified! Passed all {s.exec_res.total_count} test cases on attempt {s.attempt_num} using {s.routing_res.selected_model}.',
        })
        s.next_stage = 'finalize'
    else:
        if s.exec_res.status == 'compilation_error':
            s.failure_feedback = f'Compilation Error:\n{s.exec_res.compilation_output}'
        elif s.exec_res.status == 'time_limit_exceeded':
            s.failure_feedback = 'Time Limit Exceeded: The solution timed out (>3.0s). Algorithmic optimization required.'
        elif s.exec_res.status == 'runtime_error':
            s.failure_feedback = f'Runtime Error:\n{s.exec_res.runtime_stderr or s.exec_res.error_message}'
        else:
            first_fail = next((r for r in s.exec_res.results if not r.passed), None)
            if first_fail:
                s.failure_feedback = f'Wrong Answer on Test Case #{first_fail.test_case_index}:\nInput: {first_fail.input_data}\nExpected: {first_fail.expected_output}\nActual: {first_fail.actual_output}'
            else:
                s.failure_feedback = 'Wrong Answer on test cases.'
        s.excluded_models.append(s.routing_res.selected_model)
        s.trace_stages.append({
            'stage': f'attempt_{s.attempt_num}_escalation_decision',
            'status': 'escalating',
            'diagnostics': s.failure_feedback,
            'action': f"Failed model '{s.routing_res.selected_model}' excluded. Escalating to next best candidate with failure diagnostics.",
        })
        s.next_stage = 'advance'
    return {'run': s}


async def advance(state: WorkflowState) -> WorkflowState:
    s = state['run']
    s.attempt_num += 1
    return {'run': s}


async def finalize(state: WorkflowState) -> WorkflowState:
    s = state['run']
    async with services.AsyncSessionLocal() as session:
        stmt = select(CodingSubmission).where(CodingSubmission.id == s.submission_id)
        res = await session.execute(stmt)
        sub_rec = res.scalar_one()
        sub_rec.status = s.final_status
        sub_rec.final_solution_code = s.final_solution_code or s.current_code
        sub_rec.initial_model = s.initial_model
        sub_rec.final_model = s.attempts_data[-1]['model_id'] if s.attempts_data else None
        sub_rec.total_attempts = len(s.attempts_data)
        sub_rec.passed_test_cases = s.attempts_data[-1]['passed_tests'] if s.attempts_data else 0
        sub_rec.total_test_cases = len(s.test_cases)
        sub_rec.total_cost_usd = round(s.total_cost, 6)
        sub_rec.total_latency_ms = s.total_latency
        sub_rec.trace_json = {'stages': s.trace_stages}
        await session.commit()
    return {'run': s}


def result(s: RunData) -> dict[str, Any]:
    assert s.analysis is not None
    return {
        'submission_id': str(s.submission_id),
        'status': s.final_status,
        'final_solution_code': s.final_solution_code or s.current_code,
        'initial_model': s.initial_model,
        'final_model': s.attempts_data[-1]['model_id'] if s.attempts_data else None,
        'total_attempts': len(s.attempts_data),
        'passed_test_cases': s.attempts_data[-1]['passed_tests'] if s.attempts_data else 0,
        'total_test_cases': len(s.test_cases),
        'total_cost_usd': round(s.total_cost, 6),
        'total_latency_ms': s.total_latency,
        'attempts': s.attempts_data,
        'trace': s.trace_stages,
        'analysis': s.analysis.model_dump(),
        'predicted_rating': s.analysis.predicted_rating,
        'lower_bound': s.analysis.lower_bound,
        'upper_bound': s.analysis.upper_bound,
        'prediction_method': s.analysis.prediction_method,
    }


def build_graph():
    graph = StateGraph(WorkflowState)
    for name, action in (
        ('analyze', analyze),
        ('create_submission', create_submission),
        ('check_limits', check_limits),
        ('select_model', select_model),
        ('generate', generate),
        ('run_tests', run_tests),
        ('record_attempt', record_attempt),
        ('decide', decide),
        ('advance', advance),
        ('finalize', finalize),
    ):
        graph.add_node(name, action)
    graph.add_edge(START, 'analyze')
    graph.add_edge('analyze', 'create_submission')
    graph.add_edge('create_submission', 'check_limits')
    graph.add_conditional_edges(
        'check_limits',
        lambda state: state['run'].next_stage,
        {'select_model': 'select_model', 'finalize': 'finalize'},
    )
    graph.add_edge('select_model', 'generate')
    graph.add_conditional_edges(
        'generate',
        lambda state: state['run'].next_stage,
        {'run_tests': 'run_tests', 'advance': 'advance'},
    )
    graph.add_edge('run_tests', 'record_attempt')
    graph.add_edge('record_attempt', 'decide')
    graph.add_conditional_edges(
        'decide',
        lambda state: state['run'].next_stage,
        {'finalize': 'finalize', 'advance': 'advance'},
    )
    graph.add_edge('advance', 'check_limits')
    graph.add_edge('finalize', END)
    return graph.compile()


_graph = build_graph()


async def execute_problem(**kwargs: Any) -> dict[str, Any]:
    run = RunData(**kwargs)
    # A failed completed attempt visits seven nodes. Budget for setup, the final
    # guard/finalization, and END too; this is not a replacement attempt limit.
    finished = await _graph.ainvoke(
        {"run": run},
        config={"recursion_limit": 10 + 8 * max(0, run.max_attempts)},
    )
    return result(finished["run"])
