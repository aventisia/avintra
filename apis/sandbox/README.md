# Sandbox API

Runs the chat assistant's Python code in one locked-down container per person. Commercial/Enterprise only; off unless
`SANDBOX_ENABLED=true` and the `sandbox` compose profile is on (see `deploy/docker/HOSTING.md`).

## Boundary

- **The only component that talks to the Docker daemon** (`/var/run/docker.sock`). Socket access is root on the host, so it is
  mounted here and nowhere else; LLM Pipeline never gets it.
- Publishes no port. It joins only the internal `sandbox-control` network shared with LLM Pipeline, and every call carries the
  bearer `SANDBOX_API_TOKEN`.
- Receives only its own settings, never the whole `.env`. It never sees a user token, connector credential or model key.
- Touches only containers labelled `avintra.sandbox=1`. Every container is described by `build_container_args()` in
  `app/docker_runtime_ee.py`; no caller chooses an image, mount, network, capability or device.
- The caller sends a `session_key` (sha256 of tenant and user, derived by LLM Pipeline from the signed-in user) plus the
  tenant, user and conversation ids. The conversation id says whose files the sandbox holds now and goes in the audit log.

## How a sandbox lives

- One person has one sandbox, which holds one conversation's files at a time. `PUT /v1/sessions/{key}` creates it
  (idempotent) and answers a `workspace_id`. When it comes from another conversation than the one the sandbox holds, it is
  refused with `429 user_busy` while code runs. Otherwise leftover processes are killed, `/workspace`, `/tmp` and `/dev/shm`
  are emptied, installed packages (`.pylib`) included, and a new `workspace_id` is issued. A wipe that fails or takes over 20 seconds replaces the container instead. `created` is true when the call started a new
  workspace, either way. While the workspace has not run code yet the answer also has `previous_end` (`switched`, `reaped` or
  `lost`) when it replaced an earlier workspace of the same conversation. At most `SANDBOX_MAX_LIVE` (default 2) sandboxes
  exist; beyond that is `429 limit_reached`. That is a safety limit, not a capacity plan.
- Exec and the file calls must send the `workspace_id` they were given. After a switch the old one is refused as
  `404 no_such_sandbox`, so a chat that was cleared out never runs in, or reads, the next chat's files. A second exec while
  code runs is refused as `429 user_busy`. Refused calls ran nothing and are not audited. Deploy `sandbox-api` and the LLM
  Pipeline together: the lease is required on every call.
- `POST /v1/sessions/{key}/exec` runs code as a fresh `python -I` process (`timeout -s KILL`). Files in `/workspace` persist
  between runs, variables do not. Output is capped at 64 KB: the run is stopped when it passes the cap (`output_limit_hit`,
  exit code `null`), so files it would have written afterwards are lost. Files new under `/workspace/outputs` are listed in the
  reply. Runtime noise in `stderr` (gVisor's `waiting on pid` line, the `runpy` frame) is removed, and a run the runtime killed
  reports `exit_code` `null`, never gVisor's 128.
- `PUT|GET /v1/sessions/{key}/files` writes and reads files in `/workspace` (never `.run`).
- Idle for `SANDBOX_IDLE_TTL_S` (3 min; the LLM Pipeline copies the chat's files back into the next sandbox) or older than `SANDBOX_MAX_LIFETIME_S` (4 h): removed by a 30 s reaper.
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

Stdout is JSON lines. Each exec reply or error, an unexpected failure included, also carries `audit_entry`: conversation,
sandbox, the code (capped, secret-looking values replaced by `[REDACTED]` by pattern, so not a guarantee), outcome, exit
code, error, timing and produced file names. It holds no stdout or stderr. The Workspace API adds the tenant, user, receive
time and code hash. LLMPipeline posts it under the signed-in user's token plus a short-lived token it signs, so the sandbox
service writes no audit files and holds no database credential. A summary line of counters is logged
every minute.

## Develop

```
pip install -r requirements-dev.txt
python -m pytest
```

Tests use a fake runtime; real isolation is checked by `tests/sandbox/` on a Docker host.
