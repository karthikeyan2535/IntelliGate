# IntelliGate: Project Deep Dive

## 1. What the project is

IntelliGate is a verification-driven LLM router for coding problems. It does not simply ask one model for code and return the answer. The backend:

1. Accepts a programming problem and test cases.
2. Classifies the problem and predicts a continuous Codeforces-style difficulty rating.
3. Selects a coding model using empirical quality, cost, latency, difficulty, and routing policy data.
4. Generates source code through the project’s own provider adapters.
5. Executes the code against the supplied tests through the configured execution backend.
6. Inspects compiler, runtime, timeout, and wrong-answer results.
7. Retries with diagnostics and escalation when the attempt fails, subject to attempt, cost, and latency limits.
8. Returns the generated solution, verification results, accounting, analysis, and trace.

The frontend is a React/Vite single-page application. The backend is FastAPI/Uvicorn. The repository also contains the earlier multi-tenant gateway, analytics, benchmark, database, and LangGraph implementations, but the private production entrypoint intentionally exposes only the core coding workflow.

## 2. Current live deployment

- **Frontend:** [https://intelligate-router.onrender.com](https://intelligate-router.onrender.com)
- **Backend:** [https://intelligate-api-k7ie.onrender.com](https://intelligate-api-k7ie.onrender.com)
- **Health check:** [https://intelligate-api-k7ie.onrender.com/health](https://intelligate-api-k7ie.onrender.com/health)
- **Platform:** Render static site plus Render Docker web service.
- **Current deployment mode:** single-process private release, no PostgreSQL required for the live demo.
- **Latest stateless pipeline change:** commit `c4aeaf3`.

The frontend is built independently and receives `VITE_API_BASE_URL` at build time. The backend receives `CORS_ORIGINS` and permits the deployed frontend origin. The API’s CORS parser accepts either a JSON array or a comma-separated list.

## 3. Repository layout

### Backend

- [`backend/app/private_main.py`](../backend/app/private_main.py) is the production/private FastAPI entrypoint. It exposes health, readiness, verification, difficulty prediction, and the core submission route.
- [`backend/app/api/v1/coding.py`](../backend/app/api/v1/coding.py) defines coding request schemas and the database-backed coding API.
- [`backend/app/verification/engine.py`](../backend/app/verification/engine.py) contains the legacy end-to-end verification loop.
- [`backend/app/verification/graph.py`](../backend/app/verification/graph.py) contains the LangGraph implementation and parity-oriented workflow code.
- [`backend/app/routing/coding_router.py`](../backend/app/routing/coding_router.py) performs model selection for coding tasks.
- [`backend/app/generation/code_generator.py`](../backend/app/generation/code_generator.py) calls provider adapters and normalizes generated code and usage accounting.
- [`backend/app/analysis/coding_analyzer.py`](../backend/app/analysis/coding_analyzer.py) combines structured features and ML difficulty prediction.
- [`backend/app/analysis/ml_difficulty/`](../backend/app/analysis/ml_difficulty/) contains the Sentence-BERT embedder, structured feature extractor, LightGBM predictors, training assets, and calibration metadata.
- [`backend/app/providers/`](../backend/app/providers/) contains the project-owned Gemini, Groq, OpenAI-compatible, and registry adapters.
- [`backend/app/execution/`](../backend/app/execution/) contains local, remote, Render Sandbox, Piston, disabled, and JDoodle execution adapters.
- [`backend/app/database/`](../backend/app/database/) and the Alembic directories contain the optional PostgreSQL schema and migrations.

### Frontend

- [`frontend/src/App.jsx`](../frontend/src/App.jsx) assembles the application shell and views.
- [`frontend/src/components/PlaygroundView.jsx`](../frontend/src/components/PlaygroundView.jsx) is the main problem-entry and pipeline-execution UI.
- [`frontend/src/services/api.js`](../frontend/src/services/api.js) is the native `fetch` API client.
- [`frontend/package.json`](../frontend/package.json) and [`frontend/package-lock.json`](../frontend/package-lock.json) define the reproducible frontend build.

### Deployment and documentation

- [`render.yaml`](../render.yaml) describes the Render backend and frontend services.
- [`backend/Dockerfile`](../backend/Dockerfile) builds the backend image, installs locked dependencies, downloads the embedding model at build time, verifies model checksums, and runs as a non-root user.
- [`backend/requirements.lock`](../backend/requirements.lock) is the backend dependency lockfile.
- [`docs/production-readiness.md`](./production-readiness.md) records production-readiness decisions and limitations.
- [`README.md`](../README.md) contains the high-level project description and live links.

## 4. End-to-end coding workflow

### Request

The frontend sends a submission to:

```text
POST /api/v1/coding/submissions
```

The payload contains the title, statement, constraints, language, routing mode, optional direct model, attempt limit, cost budget, and test cases. Supported source languages are Python, C++, and Java through the execution adapter selected by `EXECUTION_BACKEND`.

### Analysis

The analyzer produces:

- algorithm family and task type;
- predicted rating;
- lower and upper uncertainty bounds;
- difficulty tier;
- prediction method;
- structured metadata used by the router.

The ML predictor combines:

- a 384-dimensional `sentence-transformers/all-MiniLM-L6-v2` embedding;
- 24 structured numerical features;
- three LightGBM quantile models for median, lower, and upper predictions;
- conformal calibration metadata.

The trained artifacts are included in the Docker image. The image verifies their SHA-256 checksums during the build. The embedding model is loaded from local bundled files with offline Hugging Face settings at runtime.

### Routing

The coding router evaluates configured model profiles using empirical quality, expected solve probability, cost, latency, difficulty, and escalation exclusions. The default live demo selected `openai/gpt-oss-20b` through the Groq adapter in the verified smoke test.

Available routing policies include intelligent routing, lowest-cost routing, direct selection, and baseline policies. Baseline benchmark modes are rejected by the private release entrypoint.

### Generation

The selected provider adapter receives a structured coding prompt. The generator extracts source code, explanation, complexity estimates, token usage, latency, and cost. Provider secrets stay in environment variables and are not sent to the browser.

### Execution and verification

The current Render deployment uses the JDoodle execution adapter. The adapter sends the language, source, standard input, and JDoodle credentials to the hosted execution API. The backend supports Python, C++, and Java mappings.

The result is classified as accepted, wrong answer, compilation error, runtime error, or time-limit exceeded. A failed attempt produces diagnostics that are passed into the next generation attempt.

### Retry and escalation

The loop keeps cumulative cost and latency, excludes failed models, and stops when any of the following occurs:

- all tests pass;
- the maximum attempt count is reached;
- the cost budget is exhausted;
- the latency budget is exhausted;
- no eligible model remains;
- provider or execution services are unavailable.

The returned trace records analysis, routing, generation, verification, escalation, and stop decisions.

## 5. Legacy versus LangGraph

Both implementations exist:

- **Legacy:** [`backend/app/verification/engine.py`](../backend/app/verification/engine.py)
- **LangGraph:** [`backend/app/verification/graph.py`](../backend/app/verification/graph.py)
- **Parity tests:** [`backend/tests/integration/test_coding_graph_parity.py`](../backend/tests/integration/test_coding_graph_parity.py)

The production/private entrypoint currently requires `CODING_WORKFLOW_ENGINE=legacy`. This keeps the deployed behavior aligned with the established implementation while the graph version remains available for parity testing and controlled migration. The graph state is designed to carry the problem, attempts, test results, token counts, cost, and workflow decisions.

## 6. Stateless deployment behavior

The live demo runs without `DATABASE_URL`. In this mode:

- the service can start without PostgreSQL;
- the full submission workflow still runs;
- a UUID is generated for the response;
- submission, attempt, and final-state rows are not written;
- results exist only for the duration of the request;
- history, submission listing, and persisted submission-detail endpoints are unavailable.

The database-backed path remains available when `DATABASE_URL` is configured. The stateless path uses the same legacy verification loop and does not weaken attempt, cost, latency, provider, or execution controls.

## 7. Security and resource boundaries

- Provider credentials are read from environment variables.
- The frontend does not receive provider credentials.
- The backend image runs as a non-root user.
- Model files are bundled and verified during image construction.
- The private entrypoint exposes a reduced route surface and hides OpenAPI documentation.
- Request rate limiting and a concurrency boundary are applied by `PrivateBoundary`.
- The execution adapter is selected explicitly by environment configuration.
- JDoodle is a third-party hosted execution service; it is not the same isolation boundary as a self-hosted sandbox container.
- Code execution remains dependent on the configured third-party execution service being available and correctly credentialed.

## 8. Environment variables

### Core runtime

- `ENVIRONMENT=production`
- `DEBUG=false`
- `PORT=10000`
- `CODING_WORKFLOW_ENGINE=legacy`
- `ENABLED_MODELS` — comma-separated model IDs allowed in the private release.
- `CORS_ORIGINS` — the frontend origin, either as a JSON list or comma-separated values.
- `REQUESTS_PER_MINUTE` — request rate limit.

### Providers

- `GROQ_API_KEY`
- `GEMINI_API_KEY`
- optional compatible-provider keys according to the adapter configuration.

### Execution

- `EXECUTION_BACKEND=jdoodle`
- `JDOODLE_CLIENT_ID`
- `JDOODLE_CLIENT_SECRET`
- optional language version-index variables supported by the JDoodle adapter.

### Optional persistence

- `DATABASE_URL` — PostgreSQL async connection string. Omit it for the live stateless demo; set it to enable persistence and history.

Never commit actual values. The repository’s `.env` file is local configuration and should remain ignored and untracked.

## 9. Build and deployment

### Backend image

The backend Docker build:

1. Uses a pinned Python 3.12 slim base image.
2. Installs locked binary dependencies.
3. Runs `pip check`.
4. Downloads and saves the embedding model under `/opt/models`.
5. Copies the application and model checksum manifest.
6. Verifies model artifacts and performs an import/embedding smoke check.
7. Creates a non-root runtime user.
8. Starts the service with [`backend/start_render.sh`](../backend/start_render.sh).

### Render services

The Blueprint defines:

- `intelligate-api` as a Docker web service;
- `intelligate-router` as a static site built with `npm ci && npm run build`.

Render’s free service may sleep between requests, so the first request after inactivity can be slower. The embedding model and Torch stack also make backend image construction and cold starts relatively heavy.

## 10. Tests and verification evidence

The repository includes unit, security, integration, routing, accounting, caching, and graph-parity tests under [`backend/tests/`](../backend/tests/). The live deployment was verified with:

- backend health request returning HTTP 200;
- frontend-to-backend CORS preflight returning HTTP 200;
- a live Python sum problem returning HTTP 200;
- one generated model attempt;
- one accepted test case;
- returned model, cost, latency, attempt, and trace fields.

The local Windows Python installation in this environment was not usable for a normal `py_compile` run because its interpreter was misconfigured. Render’s Docker build completed successfully, including dependency installation, model verification, and runtime startup.

## 11. Current limitations

1. Stateless mode does not retain history after the request ends.
2. JDoodle is a hosted third-party execution dependency and requires valid credentials and quota.
3. The LangGraph workflow is not the production default yet; legacy remains enforced for the private release.
4. The backend image is larger and slower to build than a provider-only API because it contains Torch, spaCy, LightGBM, and trained model assets.
5. Render free-tier cold starts and resource limits can affect latency.
6. The public demo is intended for portfolio/demo traffic, not unrestricted production abuse.

## 12. Practical request path

```text
Browser
  -> Render static site
  -> VITE_API_BASE_URL
  -> FastAPI private entrypoint
  -> rate/concurrency boundary
  -> difficulty analysis
  -> coding router
  -> provider adapter
  -> JDoodle execution API
  -> verification and retry loop
  -> JSON result (in-memory when stateless)
```

IntelliGate’s defining behavior is the closed loop: **estimate difficulty, route, generate, execute, verify, diagnose, retry or finish under explicit budgets**.

## 13. Interview-ready workflow explanation

### One-sentence explanation

IntelliGate is an agentic coding system whose **code-controlled controller** repeatedly selects an appropriate model, asks it for a solution, executes that solution against tests, and escalates with concrete failure diagnostics until it succeeds or a hard budget is reached.

### Workflow diagram

```mermaid
flowchart TD
    A[Problem + test cases] --> B[Validate request limits]
    B --> C[Difficulty analysis]
    C --> C1[Sentence-BERT 384d embedding]
    C --> C2[Structured 24-feature vector]
    C1 --> D[LightGBM quantile prediction]
    C2 --> D
    D --> E[Rating + uncertainty bounds + task family]
    E --> F[Model router]
    F --> G[Selected provider adapter]
    G --> H[Generate code]
    H --> I[JDoodle execution for Python/C++/Java]
    I --> J{Tests pass?}
    J -->|Yes| K[Return accepted solution + trace]
    J -->|No| L[Classify failure and build diagnostics]
    L --> M{Attempt, cost, latency limits?}
    M -->|Continue| F
    M -->|Stop| N[Return failure/partial result + trace]
```

### How to describe one request in an interview

1. **Input:** the user provides a problem, language, test cases, and optional routing/budget settings.
2. **Analysis:** IntelliGate extracts structured signals and computes an embedding. LightGBM predicts the expected difficulty and uncertainty interval.
3. **Decision:** the router scores eligible models using empirical performance profiles, predicted difficulty, quality, cost, latency, and models already excluded after failures.
4. **Action:** the selected provider adapter generates code. Provider-specific HTTP details stay behind IntelliGate’s own adapters.
5. **Verification:** code is sent to the configured execution service and compared with expected outputs.
6. **Adaptation:** compilation errors, runtime errors, timeouts, and wrong answers become targeted diagnostics for the next attempt.
7. **Termination:** the controller returns as soon as the solution is accepted or a configured attempt/cost/latency limit is reached.

## 14. Interview questions and answers

### Why is IntelliGate agentic rather than a traditional workflow?

It is agentic because the system maintains a changing execution state and adapts its next model/action based on observations from the previous action. A fixed workflow would call one model once and return its output. IntelliGate observes test results, excludes failed models, constructs failure-specific feedback, and changes the next generation attempt while respecting explicit budgets.

The system is **bounded agentic**, not autonomous. It cannot invent new tools, change its safety policy, or spend indefinitely. The controller owns the state machine, and every transition is constrained by code.

### Does the LLM decide the next action, or does your code?

The code decides the next action. The LLM only generates a candidate solution and explanation. Routing, retry counts, model exclusion, execution, pass/fail classification, escalation, cost accounting, and stop conditions are deterministic application logic. This makes the behavior testable and prevents a provider from deciding to bypass verification or exceed a budget.

### Why use LightGBM instead of an LLM for difficulty prediction?

Difficulty prediction is a structured regression problem, not a generation problem. LightGBM is:

- inexpensive and CPU-friendly at inference time;
- deterministic and easy to benchmark;
- effective on mixed numerical, categorical, and sparse problem features;
- able to produce separate quantile models for median and uncertainty bounds;
- independent of provider availability, API quotas, and prompt variability.

The semantic signal still comes from a frozen Sentence-BERT embedding. LightGBM combines that embedding with structured constraints and produces a calibrated numeric estimate. An LLM could provide a useful heuristic, but it would add cost, latency, non-determinism, and a second provider dependency to every request.

### How does the routing algorithm work?

The router first filters the model profile registry by provider availability, enabled-model configuration, direct-selection policy, circuit state, and models excluded by earlier failures. It then estimates the utility of each candidate from empirical quality/solve probability, predicted problem difficulty, cost, latency, and uncertainty/risk weights. The selected candidate is the highest eligible utility under the remaining cost and latency budgets.

After a failed attempt, the model is excluded for that request and the next eligible candidate receives the failure diagnostics. This is escalation based on evidence, not random retrying.

### Explain the evaluation harness.

The repository includes unit and integration tests for analysis, routing, accounting, provider secret transport, security boundaries, caching, circuit breakers, and coding workflow behavior. The coding harness mocks providers and execution results so the same problem can be run through legacy and LangGraph implementations and their outputs compared.

The evaluation artifacts also include a held-out coding benchmark and ML difficulty evaluation. The harness records pass rate, pass@1, attempts, escalation rate, latency, token usage, cost, and difficulty-prediction metrics. It deliberately separates mocked repeatable evaluation from live-provider smoke tests, because live provider results can change with quota, model version, and network conditions.

### How was the 71.4% cost reduction calculated?

The reported reduction compares the average inference cost per verified accepted solution for IntelliGate’s routing policy against the selected baseline:

```text
cost reduction = (baseline cost - IntelliGate cost) / baseline cost × 100
```

Using the recorded benchmark averages of approximately `$0.00412` for the comparison baseline and `$0.00118` for IntelliGate:

```text
(0.00412 - 0.00118) / 0.00412 × 100 ≈ 71.4%
```

This is an inference-cost comparison, not a claim about total infrastructure cost or provider pricing in every deployment.

### Is a dataset of 30 problems sufficient to establish that result?

No. Thirty problems can demonstrate an experiment and expose workflow behavior, but it is too small to establish a general production-level cost reduction with high confidence. The result should be described as an observed result on that held-out sample, not a universal guarantee.

A stronger claim would require a larger, stratified, contamination-controlled benchmark; fixed model versions; repeated trials; confidence intervals; provider and latency accounting; and a preregistered comparison policy. The project’s honest position is that the 71.4% number is useful evidence, not final scientific proof.

### How does IntelliGate handle hallucinated code?

It treats generated code as untrusted until it passes execution-based verification. The generator is constrained to return source code, but formatting constraints alone do not establish correctness. The code is compiled/interpreted by the execution backend and run against explicit test cases. Compilation errors, runtime errors, timeouts, and wrong answers are captured as structured diagnostics. Failed attempts are not marked accepted and are fed into a bounded repair/escalation loop.

Hidden tests, adversarial inputs, and broader benchmark coverage are still necessary for stronger correctness guarantees. Passing the supplied tests is evidence of verification, not a proof of correctness for every possible input.

### Why didn’t you use LangGraph as the production default?

LangGraph is a good fit for making stateful nodes and transitions explicit, and IntelliGate includes a graph implementation plus parity tests. It was not selected as the production default for the first deployment for four reasons:

1. **Behavior preservation:** the legacy loop was already working and had established difficulty, routing, generation, execution, retry, accounting, and database behavior.
2. **Migration risk:** changing orchestration can alter exception propagation, state serialization, retry boundaries, timing, or when accounting is committed.
3. **Dependency and memory cost:** LangGraph brings additional LangChain ecosystem dependencies even though IntelliGate intentionally keeps its own provider adapters.
4. **Operational evidence:** the production release needed a small, predictable image and a proven path first. LangGraph should become the default only after parity tests cover accepted, retry, failure, and budget-limit cases on the same mocked inputs and after live smoke tests match.

So the choice was conservative engineering, not a claim that LangGraph is incapable. The graph remains available behind `CODING_WORKFLOW_ENGINE=langgraph` for controlled testing and future migration.

### How do you securely execute generated code?

The application does not execute generated source in the FastAPI process. It delegates execution to the configured execution adapter. The current Render deployment uses JDoodle, a hosted execution service, so the generated code runs outside the backend process and the backend receives normalized results.

The request is bounded by language-specific execution behavior, a hard request timeout, test-case limits, rate limits, concurrency limits, and workflow budgets. Provider secrets are server-side environment variables and are not passed to generated code or the browser.

For a stronger isolation posture than the hosted demo, the project also contains local/remote sandbox adapters and a containerized runner design. Those should be deployed as a separate non-root, no-network runner service with CPU, memory, process, timeout, output, and process-tree limits. JDoodle is convenient for a public portfolio deployment, but it is a third-party trust boundary and should be described that way.
