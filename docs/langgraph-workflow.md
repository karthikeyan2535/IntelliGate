# Optional LangGraph coding workflow

For the separate core-only deployment work, see
[production readiness](production-readiness.md). The workflow parity results
below do not certify execution isolation, public access control, or deployment.

## Final selection: legacy

Keep `CODING_WORKFLOW_ENGINE=legacy` for the current application. The parity
suite passed 32 checks, and the full suite passed 87 tests during implementation.
LangGraph provided no demonstrated correctness or inference-cost improvement
for this sequential workflow and adds dependencies and execution overhead.
It remains an opt-in experiment for future workflow requirements.

Local comparison on December 10, 2026: 100 measured runs per implementation per
case, five warmups, alternating execution order, with identical paired results.

| Scenario | Legacy median | LangGraph median |
| --- | ---: | ---: |
| First-attempt success | 0.653 ms | 14.954 ms |
| Successful retry | 0.750 ms | 25.285 ms |
| Three-attempt limit | 0.888 ms | 37.774 ms |
| Cost limit reached | 0.634 ms | 16.869 ms |

These are orchestration-only timings with mocked ML, provider, execution, and
database services. They are not end-to-end latency predictions or live-model
benchmarks. Real inference can dominate latency. Reproduce with
[compare_coding_workflows.py](../scripts/compare_coding_workflows.py) using an
environment containing the backend and optional graph dependencies:

```powershell
python scripts/compare_coding_workflows.py
```

Validation used an isolated environment reusing installed project dependencies.
No live provider or PostgreSQL validation was performed. A clean project install
check was blocked by the existing `spacy==3.8.3` pin being unavailable from the
configured package index. LangGraph remains pinned to the tested 1.0.5 release.

The coding workflow can run through LangGraph while keeping the original loop
as the default and rollback path. The submission API and benchmark runner still
call the same verification engine. Provider adapters, difficulty estimation,
model selection, prompts, sandbox execution, and database schema are unchanged.

## Enable or roll back

From `backend`, install the optional dependency into your chosen environment:

```powershell
python -m pip install -e ".[graph]"
```

Set `CODING_WORKFLOW_ENGINE=langgraph` in the backend's environment and restart
the backend. To roll back, set `CODING_WORKFLOW_ENGINE=legacy` and restart.
The default is `legacy`; it does not import LangGraph. Rollback affects new
requests and does not resume a partially completed request. An invalid setting
is rejected by configuration validation. Missing graph dependencies fail when
the graph is selected; there is no automatic fallback that could repeat calls.

LangGraph itself depends on LangChain core packages. IntelliGate does not use
LangChain provider wrappers, agents, message abstractions, or model clients.

## Execution and state

```mermaid
flowchart TD
    A[Analyze difficulty] --> B[Create submission]
    B --> C[Check attempt and cost limits]
    C -->|continue| D[Select model]
    C -->|stop| J[Finalize submission]
    D --> E[Generate code]
    E -->|generated| F[Run tests]
    E -->|provider error| I[Advance iteration]
    F --> G[Persist attempt]
    G --> H[Accept or prepare failure feedback]
    H -->|accepted| J
    H -->|failed| I
    I --> C
```

[Graph state](../backend/app/verification/graph.py) holds a per-invocation
`RunData` object containing the problem, configuration, analysis, model decision,
attempts, test results, token counts, cost, latency, trace, and failure feedback.
Nodes return the updated state and execute sequentially. Mutable state belongs
to one invocation; it is not a checkpoint/replay contract. No checkpointer,
automatic node retries, parallel branches, or graph persistence are configured.
Database sessions are opened inside nodes and never stored in state.

The graph's step ceiling scales with the requested attempt limit; it does not
replace that limit. Existing submission and attempt tables remain the source of
persisted results. Each attempt is committed separately, as in the old loop.

## Intentionally preserved behavior

- A provider exception consumes an iteration, but creates no attempt row and
  adds no recorded cost or latency. Previous code and feedback survive it.
- Cost is checked before starting an iteration, so one call can exceed budget.
  An accepted solution is retained even if that call exceeds the budget.
- The latency budget is passed to the router, which currently does not enforce
  it. Test execution still receives the existing three-second per-test timeout.
- Reported latency is generation latency plus peak test latency per completed
  attempt, not elapsed graph time. Graph execution adds some real overhead.
- Direct mode and router fallbacks may reuse previously failed models.
- Unsuccessful submissions finish as `wrong_answer`; attempt rows retain their
  specific execution statuses. The last generated code remains in the result.
- Unexpected routing, execution, or database exceptions propagate. Completed
  commits remain; a submission can remain `running`, just as in the old loop.
- Trace contents, ordering, API fields, rounding, and commit boundaries match
  the legacy contract. Aggregate token counts are internal graph state only.

Changes to these policies should be separate from this orchestration migration.

## Verification

Install both optional groups to run parity tests:

```powershell
python -m pip install -e ".[dev,graph]"
python -m pytest tests/integration/test_coding_graph_parity.py -q
```

The tests compare the legacy and graph paths on identical deterministic inputs,
including success, repair, persistent failure, provider errors, cost and attempt
limits, latency overrun, and unexpected exceptions. Additional cases exercise
all six real routing modes with fixed profiles, including exhausted exclusions,
and compare HTTP submission responses and history. SQLite databases verify
actual ORM writes and snapshots after each commit. Only generated identifiers
and timestamps are normalized; attempt foreign keys are checked separately.

ML inference, provider responses, and sandbox execution are mocked in the parity
suite. This verifies orchestration equivalence, not live-model correctness or
PostgreSQL-specific behavior. The original component tests remain separate.
