# Sandbox API

Runs the chat assistant's Python code in one locked-down container per conversation. Commercial/Enterprise only; off unless
`SANDBOX_ENABLED=true` and the `sandbox` compose profile is on (see `deploy/docker/HOSTING.md`).

## Boundary

- **The only component that talks to the Docker daemon** (`/var/run/docker.sock`). Socket access is root on the host, so it is
  mounted here and nowhere else; LLM Pipeline never gets it.
- Publishes no port. It joins only the internal `sandbox-control` network shared with LLM Pipeline, and every call carries the
  bearer `SANDBOX_API_TOKEN`.
- Receives only its own settings, never the whole `.env`. It never sees a user token, connector credential or model key.
- Touches only containers labelled `avintra.sandbox=1`. Every container is described by `build_container_args()` in
  `app/docker_runtime_ee.py`; no caller chooses an image, mount, network, capability or device.
- The caller sends a `session_key` (sha256 of tenant, user and conversation, derived by LLM Pipeline from the signed-in user)
  plus the tenant, user and conversation ids, which only the audit log uses.

## How a sandbox lives

- `PUT /v1/sessions/{key}` creates it (idempotent) and answers `created`. While the sandbox has not run code yet it also
  answers `previous_end` (`replaced`, `reaped` or `lost`) when it replaced a sandbox of the same conversation. At most
  `SANDBOX_MAX_LIVE` (default 2) exist, and `SANDBOX_MAX_PER_USER` (default 1) per user: a user's new conversation replaces
  their own idle sandbox (its files are lost), or is `429 user_busy` while that one runs code. The server-wide limit is
  `429 limit_reached`. These are safety limits, not a capacity plan; raising `SANDBOX_MAX_PER_USER` is the knob for users who
  work in several chats at once.
- `POST /v1/sessions/{key}/exec` runs code as a fresh `python -I` process (`timeout -s KILL`). Files in `/workspace` persist
  between runs, variables do not. Output is capped at 64 KB: the run is stopped when it passes the cap (`output_limit_hit`,
  exit code `null`), so files it would have written afterwards are lost. Files new under `/workspace/outputs` are listed in the
  reply. Runtime noise in `stderr` (gVisor's `waiting on pid` line, the `runpy` frame) is removed, and a run the runtime killed
  reports `exit_code` `null`, never gVisor's 128.
- `PUT|GET /v1/sessions/{key}/files` writes and reads files in `/workspace` (never `.run`).
- Idle for `SANDBOX_IDLE_TTL_S` (10 min) or older than `SANDBOX_MAX_LIFETIME_S` (4 h): removed by a 30 s reaper.
- On start, every labelled container is removed; nothing is adopted.
- `GET /healthz` (no token) checks Docker and that the configured runtime is registered.

## Runtime

`SANDBOX_RUNTIME` is `runsc` (gVisor) on servers and `runc` on Mac, Windows and developer machines. The service refuses to start
with anything else when `ENV=production`.

IMPORTANT NOTE: all file and code transfer goes through `docker exec` and stdin, never `put_archive`/`get_archive`, because under
gVisor a `--tmpfs` lives inside the sandbox and the host-side archive calls would not see it.

IMPORTANT NOTE: the container's keeper process runs as uid 10002 and code runs as uid 10001, so the `kill -9 -1` cleanup after a
timeout cannot stop the container.

## Audit and logs

Stdout is JSON lines. Each run also appends one line to `$SANDBOX_AUDIT_DIR/audit-YYYY-MM-DD.jsonl`: time, tenant, user,
conversation, sandbox, code hash, the code and the stdout and stderr (capped, secret-looking values replaced by `[REDACTED]`
by pattern, so not a guarantee), exit code, error, timing, files. Failed runs are logged too. Nothing rotates the files.
A summary line of counters is logged every minute.

## Develop

```
pip install -r requirements-dev.txt
python -m pytest
```

Tests use a fake runtime; real isolation is checked by `tests/sandbox/` on a Docker host.
