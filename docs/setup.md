# Local setup, recovery and verification

All commands assume the repository root and a private, trusted workstation. Supported local demonstration target: macOS on Apple Silicon. Portable uses Compose to reduce host dependencies. This is not a claim that a separate operating system or remote CI has already passed.

## Choose a profile

| Requirement | Quick | Full Local | Portable |
|---|---|---|---|
| Host Python | 3.13 | 3.13 | Only for optional smoke client |
| Database tools on host | PostgreSQL 18 | None | None |
| Current local Docker Desktop / Engine and Compose | No | Yes | Yes |
| Data | Small, disposable SQL fixture | Separate training company and ORM | Same as Quick |
| Default assistant port | 8097 | 8098 | 8097 |
| Additional ports | None | 18069 (ERP), 18088 (optional model) | None |
| Library | Read only; optional private additions | Same | Read only |
| Local model | No | Optional; explicit compatible registry | No |

Do not connect a remote Docker context, shared database, personal model endpoint or active business instance. Build, image pulls and first-time package acquisition need network access. The prepared application does not need access to an external AI service.

### A · Quick, no Docker

Use an unprivileged POSIX account, `python3.13` and the PostgreSQL 18 binaries `initdb`, `pg_ctl`, `createdb`, `psql` on PATH. With Homebrew, prefix the current shell's path with `$(brew --prefix postgresql@18)/bin`. A PostgreSQL **service is not needed**. Keep the virtual environment outside the archive. Choose a new sibling path if the one shown already exists:

```sh
python3.13 -B scripts/check_release.py
python3.13 -m venv ../.venv-erp-assistant
. ../.venv-erp-assistant/bin/activate
python -m pip install --require-hashes --only-binary=:all: -r requirements.txt
python -m pip check
initdb --version
python -B scripts/demo.py --port 8097
```

If the port is occupied, choose a free `--port` and adjust both the browser URL and smoke command. Once Uvicorn is listening, visit [Quick](http://127.0.0.1:8097/). From a second terminal run `python3 -B scripts/smoke.py --port 8097`. Ctrl+C in the first terminal stops the app and its private database, then removes only the launcher's temporary cluster. A new start seeds a new cluster. The tools do not select an existing database or use the standard user's PostgreSQL configuration. For editable training articles supply [a private directory](knowledge.md) via `--library`. Avoid concurrent editors or different launches sharing that directory.

### B · Full Local

Use the same virtual environment without requiring PostgreSQL on PATH. Check `docker version` and `docker compose version`. First [obtain the two pinned images and check the ERP prerequisites](odoo.md). Leave space for a private sibling directory next to the repository. Never run the Odoo Compose definition separately. Full has no dependency on Quick or a pre-existing Odoo instance.

```sh
python -B scripts/full.py --port 8098
```

Use [Full](http://127.0.0.1:8098/). To enable inference instead, first complete [model registration and version checks](models.md) outside the checkout, then start with:

```sh
python -B scripts/full.py --port 8098 --model-config "$HOME/erp-models.json"
```

The tested provider is intentionally strict. Incompatible builds or missing files should not be silently replaced by cloud providers. Watch **Модели и сервисы** for the selected model and verified readiness. Read-only calculations work without inference. Run `python -B scripts/check_full.py --require-generation` at ready, or omit the final flag to verify just the required business data. A fresh login to Odoo is separate: [viewer identity and locally generated secret](odoo.md).

Ctrl+C closes the child model and API and stops the training services **only when the launcher started them**. To keep the ERP warm, start it first with `python3 -B odoo_demo/manage.py start` and then use `python -B scripts/full.py --attach`. Stop this intentionally persistent copy with `python3 -B odoo_demo/manage.py stop`. The helper validates checkout ownership before management. Reset is limited to this demonstration and is explicitly destructive; see [operator commands](odoo.md). It does not erase the optional article store.

### C · Portable, Compose

This distribution does not require the host's Python, model weights or running Postgres. Use a contemporary Docker Engine (28+ for loopback isolation) and Compose supporting health-based startup. Ensure the project name and ports are not in use. The default private bridge is `10.252.0.0/28`; choose a different unused subnet **only** for Portable via `ERP_PORTABLE_SUBNET` if necessary. A bind conflict must not be resolved by stopping or deleting a different project.

```sh
docker compose --env-file /dev/null -p erp_analyst_try3 config --quiet
docker compose --env-file /dev/null -p erp_analyst_try3 up --wait --wait-timeout 180 --build
docker compose --env-file /dev/null -p erp_analyst_try3 ps
python3 -B scripts/smoke.py --port 8097
docker compose --env-file /dev/null -p erp_analyst_try3 stop
```

Open [Portable](http://127.0.0.1:8097/) **before** stopping. The smoke command needs only a local Python 3 standard library with assertions enabled; skip the command if unavailable and use the walkthrough. To avoid a local port conflict, set `export ERP_PORTABLE_PORT=18112` first and adjust the browser URL and smoke argument. To restart after the initial build, use `up --wait --pull never --no-build` with the same project/port options. The synthetic rows live in tmpfs and reinitialize at database startup. Recreating just the app keeps the same running fixture.

The database and application containers use network mode `none`. Only a fixed relay publishes on loopback. A Unix socket directory is shared for each connection, not a TCP database port. If Docker cannot publish a bridge address, inspect the dedicated network, port and desktop status; do not enable a public listener. There is no automatic access to host models from inside a container.

## Diagnosing a blank screen

1. Use the exact printed URL. Open the **root page**, not a file, an obsolete port, a debug extension, or an unpacked frontend HTML. Launching does not change browser preferences or open developer tools.
2. Open `/health` at that same origin. Check the JSON `status`, `database` and `knowledge` fields, not just HTTP 200. `/api/v3/status` shows the actual profile, model state and examples. If the wrong profile appears, choose another port and check the new address. Never take over an unknown process.
3. For Full, run `python3 -B odoo_demo/manage.py status`, then `verify` as an operator if needed. If the private runtime directory or key permissions are invalid, do not copy private files into the repo. For inference, review the pinned build and file rights; an exhausted memory budget or occupied 18088 leaves deterministic mode available.
4. If the workspace loads but submitting fails, reload at the exact same origin, including host and port. The client sends same-origin JSON; a cross-origin dev proxy is not a supported path. In Zen use a regular tab. Do not disable browser protection to compensate.
5. In a busy process wait for the in-flight answer or the next minute's budget. A stale dialog needs a new session. If the article index fails, reindex only your own additions and verify the originals; do not replace failed data with estimates.
6. For tests use a separate virtual environment with `requirements-dev.txt` in place of `requirements.txt`. Run [the test sequence](testing.md). The optional browser environment, model registry, and orchestration experiment are separate from runtime.

## Not a hosting recipe

A future hosted demo should run a separately reviewed, disposable synthetic-only image. A TLS gateway and SSO must authenticate each visitor; bind each workspace and source identity to that visitor, default to an immutable library, remove local model administration and owner endpoints, enforce per-user budgets and private egress, and expire state with the demo. Do not forward to this Mac. The current host/origin policy deliberately rejects public proxies. Only an independently tested production identity and authorization design could change that. No deployment, public DNS or account is provisioned.


### Configuration target for a future, isolated preview

GitHub Pages can serve screenshots and a video, not this application. The following **design values**, not a Compose file, define an inexpensive interactive alternative. They are intentionally rejected by the current local program. They must never be copied over its environment, used to publish the loopback relay, or pointed at a developer laptop.

```yaml
lifecycle: design-only
origin: https://preview.example.invalid
entry:
  managed_tls: required
  sign_in: private-invite
  session_minutes: 20
  requests_per_minute_per_session: 20
  request_bytes: 8192
  response_bytes: 1048576
isolation:
  instances_per_session: 1
  max_instances: 3
  instance_cpu_limit: 1
  instance_memory_limit_mib: 768
  read_only_rootfs: true
  storage: memory-only
  internet_egress: deny
  logs: counters-and-latency-only
application:
  dataset: synthetic-quick
  database: disposable-postgres-per-session
  writable_library: false
  external_models: false
  model_administration: disabled
  erp_endpoints: disabled
```

An independent gateway would serve a browser client at a single exact HTTPS origin. Forward only static assets, status, chat, cancellation, session reset and read-only public guide retrieval. Do not mount model weights, an Odoo session, local files, a Docker socket or owner credentials. Enforce server-side ownership of each request and session, deny forwarding of arbitrary headers and deactivate unused routes in the server, not just in the UI. Collect only aggregate health counters and purge the instance when the lease expires. These quotas are starting caps, not measured production capacity.

**Before any deployment:** replace local-only identity and transport assumptions, check isolation with independent sessions, test resource limits, deletion on expiry and rollback to the last reviewed image. Confirm rights to redistribute the materials, obtain the owner's approval for the audience, destination and cost. An unauthenticated public preview is out of scope.
