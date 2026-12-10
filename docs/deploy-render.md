# Render deployment

This deployment uses a Render Static Site for the React client, a Render Web
Service for FastAPI, Neon PostgreSQL, and Render Sandboxes for isolated C++17,
Python and Java execution. Render Sandboxes are public beta; verify the current
workspace limits and billing before enabling public submissions.

## Required accounts and secrets

Create a Render API key restricted to Sandbox operations and record the Render
workspace ID. Import the image built from `render-sandbox/Dockerfile` into a
Sandbox image group and record its image ID. The web service needs these values
as secrets: `RENDER_API_KEY`, `RENDER_WORKSPACE_ID`, `RENDER_SANDBOX_IMAGE`,
`DATABASE_URL`, `GEMINI_API_KEY` and/or `GROQ_API_KEY`. Set
`ENABLED_MODELS` to the provider IDs actually available to those keys.

Create a Neon PostgreSQL database and use its pooled or direct SSL connection
string as `DATABASE_URL`. Do not commit the URL.

## Deploy

1. Push this repository to a Git provider without `.env` or any credentials.
2. Build and publish the sandbox image from the `runner` build context using a
   private registry, then import that image into Render Sandboxes:
   `docker build -f ../render-sandbox/Dockerfile -t <registry>/<name>:<tag> .`
   The image must contain
   `/opt/runner/cli.py`, `g++`, `javac`, Python, and the hardened runner guard.
3. Create the Neon database and copy its connection string into the Render
   Blueprint secret `DATABASE_URL`.
4. In Render, choose **New → Blueprint**, connect the repository, and apply
   `render.yaml`.
5. Set `VITE_API_BASE_URL` on the Static Site to the deployed API URL, for
   example `https://intelligate-api.onrender.com`.
6. Set `CORS_ORIGINS` on the API to the exact Static Site URL.
7. Set the provider keys, Render Sandbox credentials, image ID, and
   `ENABLED_MODELS` as secret environment variables.
8. Deploy the API. Its startup command runs the core Alembic migration against
   Neon before starting Uvicorn. Render health checks `/health`.
9. Deploy the Static Site and run the smoke test against its URL.

For the Render Free 512 MB service, export the embedding model before the
backend image build:

```bash
python3 -m pip install 'optimum[onnxruntime]' transformers
python3 scripts/export_embedding_onnx.py backend/models/embedding-onnx
```

Set `EMBEDDING_BACKEND=onnx` and `EMBEDDING_ONNX_DIR=/app/models/embedding-onnx`
in Render. Include the exported directory in the backend image. Run model
parity tests and an RSS measurement before making the service public; the Torch
path remains available for comparison.

Run the live checks from the repository root:

```bash
python3 scripts/smoke_render.py https://intelligate-api.onrender.com
```

The script checks health and readiness, confirms the unused benchmark route is
disabled, runs a harmless Python program, verifies network and `/proc` access
are blocked, and checks the hard execution timeout.

## Limits and rollback

The API keeps a single-process request limit, a request body cap, a concurrency
cap, and execution time/output caps. Render Free Web Services can sleep after
idle periods and have ephemeral filesystems. Submitted data belongs in Neon.
Render Sandboxes are created per execution, use `deny-all` egress, and are
terminated after the result is collected.

Render Free's 512 MB plan is currently blocked by the unchanged difficulty
model: local measurement reached about 415 MB after PyTorch/Sentence
Transformers imports and 544–548 MB after loading `all-MiniLM-L6-v2`. Do not
declare the free API service ready until an ONNX/INT8 conversion passes model
parity tests and the measured RSS fits the plan, or approve a larger Render
plan. The implementation does not silently replace the model with a heuristic.

Rollback from the Render dashboard to the previous successful deploy. Restore
the matching source revision and keep the Neon schema backward-compatible before
rolling back. Never put provider, Neon, or Render credentials in the repository.
