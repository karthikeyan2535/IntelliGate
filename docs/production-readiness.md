# Private VM release status

**Prepared locally, not deployed.** The production entry point is `app.private_main:create_private_app`. The selected workflow remains legacy. The deployment has no user accounts or application access key and exposes only core coding routes.

## Built

- [Deployment instructions](deploy-private-vm.md) describe a fresh Ubuntu VM, DNS/TLS, environment-only secrets, migration, startup, smoke tests, update and rollback.
- `docker-compose.yml` defines PostgreSQL, a non-root runner with no Docker network, a single-worker app, and a Caddy HTTPS/frontend proxy. Only ports 80 and 443 are published. The app/runner communicate through a private Unix socket. The runner receives no database or provider credentials.
- The runner applies Docker CPU, memory and PID limits, Linux Landlock filesystem restrictions, seccomp syscall restrictions, a bounded output pipe, and process-group timeout cleanup. Startup fails if these Linux restrictions are unavailable. The app has no local-execution fallback.
- The private app limits request size, concurrent requests and requests per minute, checks runner/database readiness, and exposes only problem import, difficulty prediction, submission, history and direct verification. The unused benchmark, comparison, analytics and model-reset endpoints are absent from this entry point. It refuses model IDs that provider adapters would silently replace.
- Five core coding tables have an Alembic migration. The backend image uses a pinned base digest, frozen Debian package snapshot, a hash-locked Python dependency file, pinned SentenceTransformer revision, and checksums for the committed LightGBM artifacts. The unavailable spaCy 3.8.3 pin has been replaced by 3.8.11; directly imported dependencies are declared.
- The frontend shows the core solver/history interface without an application login or access-key prompt.

## Verified here

- PostgreSQL 16 on WSL: migration upgrade, downgrade and upgrade succeeded, with all five core tables present. This was a disposable local database, not the VM database.
- Linux/WSL runner: harmless Python, C++ and Java programs succeeded; attempts to access the supervisor filesystem, create a network socket and detach from the process group failed; output and timeout limits worked. Docker cgroups were not part of this test.
- Private API tests: unused benchmark route absent, runner unavailable returned 503, and input/rate limits enforced.
- Frontend production Vite build passed. The full backend suite passed 129 tests, and 39 focused access/input/provider-secret tests passed after the Gemini key was moved from URL query parameters to the request header. The focused run includes a check that the key is absent from the request URL.

## Remaining deployment gates

1. A real Linux VM SSH destination and a DNS hostname were not provided, so no production host or live URL can be reached. No site was created or published.
2. Provider credentials are unavailable here. Current coding profiles contain old Gemini and Groq IDs. Groq's developer-tier Llama IDs were [decommissioned in August 2026](https://console.groq.com/docs/deprecations); both provider adapters currently substitute newer models for some old IDs. The private release refuses either substitution at startup because it would make model selection and cost accounting inaccurate. Refresh a profile for an accessible model and verify a billed live submission before declaring the service ready.
3. Docker is unavailable locally. Image builds, Compose startup, Caddy syntax, container network isolation, cgroup limits and the live smoke test still need to be verified on the VM. A source-level Dockerfile and Compose review is not a substitute.
4. The present checkout has uncommitted work, including changes made outside this release. Publish a reviewed release commit to the repository or transfer the exact source to the VM before following the clone/checkout instructions. Do not accidentally deploy the older remote commit.

**Do not expose this as production-ready until all four gates pass.** Use [smoke_private.py](../scripts/smoke_private.py) against the live HTTPS URL after startup. It checks readiness, harmless code, blocked malicious code and a timed-out program without calling a paid provider.
