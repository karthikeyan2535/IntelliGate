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
