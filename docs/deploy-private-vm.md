# First private deployment on one Ubuntu VM

This release uses a **single Ubuntu 24.04 x86-64 VM** with Docker Compose. It
has no user accounts or application access key. Only the proxy publishes ports;
the app and PostgreSQL are private Docker services, and the runner has no Docker
network. The runner needs Linux Landlock ABI 3 or newer and seccomp. It refuses
to start if those protections are unavailable. Do not deploy on a VM shared
with unrelated tenants; container isolation is a strong boundary for this
first private release, but not a guarantee against kernel vulnerabilities.

The DNS A/AAAA record for your chosen hostname must point to the VM and ports
80 and 443 must be open. Caddy then obtains and renews HTTPS certificates.
These are [Caddy's documented requirements](https://caddyserver.com/docs/automatic-https).
The VM must have enough disk and memory for the Python ML image, build layers,
PostgreSQL and the model cache; measure actual use on the chosen VM. No hosting
price or capacity claim is assumed here.

All commands below run on the VM as your ordinary sudo-capable user. Lines
prefixed by `#` are explanations. Replace only `<YOUR_DOMAIN>`,
`<YOUR_EMAIL>`, and `<RELEASE_COMMIT>` with real values. Do not paste secrets
into shell commands, source control, chat, or log files. The tracked
`.env.example` is reference text only. The Compose file is always called with
`--env-file /dev/null`, so it does not read a repository `.env` file.

## Install Docker and obtain the release

The following Docker package setup follows the
[official Ubuntu installation guide](https://docs.docker.com/engine/install/ubuntu/).

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl git openssl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo ${UBUNTU_CODENAME:-$VERSION_CODENAME}) stable" | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker "$USER"
newgrp docker
docker compose version
git clone https://github.com/karthikeyan2535/IntelliGate.git
cd IntelliGate
git fetch --tags origin
git checkout --detach <RELEASE_COMMIT>
```

Use a reviewed commit containing this release's files. Docker group membership
grants VM root-equivalent privileges; keep VM user access private. Check
`uname -m` is `x86_64` and `uname -r` is a kernel with Landlock ABI >= 3.

## Load environment values in this shell

The terminal prompts below do not echo secrets. Generate and save random
values in a password manager first. The PostgreSQL password must be URL-safe
(hex is recommended) and **must be reused unchanged after every update or
rollback**. At least one provider key is required. The provider must support
the selected model ID; verify its availability with that provider before use.
The current profile list is in the source. The first release defaults to the
legacy workflow and requires explicit enabled model IDs.

```bash
export DOMAIN='<YOUR_DOMAIN>'
export ACME_EMAIL='<YOUR_EMAIL>'
export RELEASE_TAG="$(git rev-parse --short=12 HEAD)"
export ENABLED_MODELS='openai/gpt-oss-20b,gemini-2.5-flash'
export REQUESTS_PER_MINUTE=60
read -rs -p 'Existing PostgreSQL password (URL-safe): ' POSTGRES_PASSWORD; echo
export POSTGRES_PASSWORD
read -rs -p 'Gemini provider key (optional): ' GEMINI_API_KEY; echo
export GEMINI_API_KEY
read -rs -p 'Groq provider key (optional): ' GROQ_API_KEY; echo
export GROQ_API_KEY
test ${#POSTGRES_PASSWORD} -ge 32
test -n "$GEMINI_API_KEY$GROQ_API_KEY"
```

Set `ENABLED_MODELS` to comma-separated IDs actually available through the
configured providers **without adapter substitution**. The existing Groq
adapter maps old Llama profile IDs to a different GPT-OSS model, and the Gemini
adapter maps old 1.5 IDs to a newer model. This release refuses both forms of
substitution at startup. Groq's [deprecation
notice](https://console.groq.com/docs/deprecations) says the Llama IDs are
unavailable to free and developer accounts; the replacement model has no
measured profile in this repository. Do not publish an inaccurate cost or
quality estimate. A validated current model/profile must be supplied before
enabling AI submissions. To generate a database password, use `openssl rand
-hex 32` **in a private terminal**, store it in a password manager, and enter it
at the silent prompt. Never regenerate the database password for an existing
PostgreSQL volume.

Before starting, create the private Unix-socket directory. Its group ID matches
the app and runner images. Both processes run without root privileges.

```bash
sudo install -d -m 0770 -o 10002 -g 20000 /var/lib/intelligate/runner
docker compose --env-file /dev/null config --quiet
docker compose --env-file /dev/null build
docker compose --env-file /dev/null up -d db runner
docker compose --env-file /dev/null ps
docker compose --env-file /dev/null run --rm --no-deps app alembic -c alembic-core.ini upgrade head
docker compose --env-file /dev/null up -d app proxy
docker compose --env-file /dev/null ps
```

If the runner cannot start, inspect `docker compose --env-file /dev/null logs
runner` and verify Landlock/seccomp support. Do not disable either protection.
Build and start fail closed if trained model artifacts are absent, the isolated
runner is unavailable, no enabled provider is configured, or the migration is
behind. The backend container has no exposed host port. The runner has no
network, provider keys, database credentials, or Docker socket.

## Check the live release

The smoke test uses Python's standard library. It checks HTTPS, health/readiness,
the removed benchmark route, a harmless program, blocked network/filesystem
access, and a timed-out program. It **does not call a live AI provider**; do a
small, reviewed coding submission separately when provider billing is enabled.

```bash
python3 scripts/smoke_private.py "https://$DOMAIN"
```

Runner-down refusal can be checked during a maintenance window. The website
will temporarily be unavailable. Restore the runner afterward:

```bash
docker compose --env-file /dev/null stop runner
python3 -c 'import os,urllib.request,urllib.error; u="https://"+os.environ["DOMAIN"]+"/api/ready"; exec("try:\n urllib.request.urlopen(u,timeout=10)\n raise SystemExit(1)\nexcept urllib.error.HTTPError as e:\n assert e.code==503")'
docker compose --env-file /dev/null start runner
python3 scripts/smoke_private.py "https://$DOMAIN"
```

The public `/health` and `/ready` URLs are unauthenticated health endpoints.
`/health` checks the app process; `/ready` checks the migration, database and runner. Use
`docker compose --env-file /dev/null ps` for Docker health state. Do not use
`docker compose config` without `--quiet`: the expanded config would print
provider and database secrets.

## Update and roll back

Use the same export and silent-prompt steps above in a new shell before every
update. Save the previous commit and a private database backup first. Backups
contain submitted code and test cases; protect them and keep them off the repo.

```bash
export PREVIOUS_TAG="$RELEASE_TAG"
git fetch --tags origin
git checkout --detach <RELEASE_COMMIT>
export RELEASE_TAG="$(git rev-parse --short=12 HEAD)"
umask 077
mkdir -p "$HOME/intelligate-backups"
docker compose --env-file /dev/null exec -T db pg_dump -U intelligate -d intelligate -Fc > "$HOME/intelligate-backups/before-$RELEASE_TAG.dump"
docker compose --env-file /dev/null build
docker compose --env-file /dev/null run --rm --no-deps app alembic -c alembic-core.ini upgrade head
docker compose --env-file /dev/null up -d --no-build app proxy runner
python3 scripts/smoke_private.py "https://$DOMAIN"
```

If an update fails and its schema is backward-compatible, use the previous
source commit and image tags; do not run `docker compose down --volumes`:

```bash
git checkout --detach "$PREVIOUS_TAG"
export RELEASE_TAG="$PREVIOUS_TAG"
docker compose --env-file /dev/null up -d --no-build app runner proxy
python3 scripts/smoke_private.py "https://$DOMAIN"
```

If a future migration is **not** backward-compatible, stop traffic and restore
the matching backup in a controlled maintenance window before rolling back.
Never casually run `alembic downgrade` on live user data. The first migration
creates five core coding tables. Subsequent schema changes require their own
reviewed migration and rollback procedure.

The provider and database secret values live only in the VM environment used by
Compose and the resulting container environments. Docker administrators can inspect
container environments; restrict Docker/SSH access accordingly. Do not enable proxy or Uvicorn
access logs for this release.
