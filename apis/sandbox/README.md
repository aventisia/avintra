# Sandbox API

Runs the Python code of the chat assistant, chat agents and signed-in voice calls in one locked-down container per person, and automations' code in one container per run. Commercial/Enterprise only; off unless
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
  workspace, either way. With `fresh: true` (Run again) an existing sandbox is wiped the same way even for the same conversation, after the
  usage limits are checked. While the workspace has not run code yet the answer also has `previous_end` (`switched`, `reaped`, `evicted` or
  `lost`) when it replaced an earlier workspace of the same conversation. A new sandbox also goes through admission
  ("Capacity").
- Exec and the file calls must send the `workspace_id` they were given. After a switch the old one is refused as
  `404 no_such_sandbox`, so a chat that was cleared out never runs in, or reads, the next chat's files. A second exec while
  code runs is refused as `429 user_busy`. Refused calls ran nothing and are not audited. Deploy `sandbox-api` and the LLM
  Pipeline together: the lease is required on every call.
- `POST /v1/sessions/{key}/exec` runs code as a fresh `python -I` process (`timeout -s KILL`). Files in `/workspace` persist
  between runs, variables only with `keep_variables: true` ("Kept variables"). Output is capped at 64 KB: the run is stopped when it passes the cap (`output_limit_hit`,
  exit code `null`), so files it would have written afterwards are lost. Files new under `/workspace/outputs` are listed in the
  reply. Runtime noise in `stderr` (gVisor's `waiting on pid` line, the `runpy` frame) is removed, and a run the runtime killed
  reports `exit_code` `null`, never gVisor's 128.
- `PUT|GET /v1/sessions/{key}/files` writes and reads files in `/workspace` (never `.run`).
- Idle for `SANDBOX_IDLE_TTL_S` (3 min; the LLM Pipeline copies the chat's files back into the next sandbox) or older than `SANDBOX_MAX_LIFETIME_S` (4 h): removed by a 30 s reaper.
- `DELETE /v1/sessions/{key}` removes it. With `workspace_id` it does so only while that workspace is current, so a call
  that ends never removes a sandbox another chat has taken over.
- On start, every labelled container is removed; nothing is adopted.
- `GET /healthz` (no token) checks Docker and that the configured runtime is registered.

## Kept variables

`keep_variables` on exec has three values. `true` runs the code in one long-lived interpreter per sandbox, fed over its
stdin, so variables and imports stay for the chat's next run. `false` discards that interpreter and runs a fresh process.
Left out, the run is a fresh process and the interpreter is left alone (a skill's script).

- Code run in the interpreter reads `/dev/null` as stdin. Each run ends with a marker holding a per-run nonce on stdout and
  stderr. A run that does not end with it (time or output limit, out of memory, `os._exit`) kills the interpreter.
- The code can read the nonce, so a marker proves nothing about the run: the service takes only a well-formed status and
  keeps no more than a marker's length of output in memory. Threads, or a printed marker, can leave code running after
  its run has ended and its slot is free, inside the sandbox's own limits.
- A sandbox holding variables is idle-removed after `SANDBOX_KEPT_IDLE_TTL_S` (10 min) and, like any other, earlier when
  room is needed.
- The reply's `variables_lost` is true once, on the first `keep_variables: true` run after a chat's variables went, or on the
  run that lost them. This memory is lost when the service restarts.

## Automation code runs

- `POST /v1/runs` creates a sandbox with no network, runs the code and removes the sandbox. It is never in the session
  table, so chat cannot reuse, count or evict it, and nothing carries over to another run.
- Its slots and daily seconds (`SANDBOX_AUTOMATION_*`) are separate from chat's. A call waits at most 3 s for a slot and
  free memory, then answers `429 still_waiting`; the caller asks again with `waited_s`, the time the run has waited so far,
  which also keeps its place in the queue. Past `SANDBOX_AUTOMATION_QUEUE_WAIT_S` it is `429 limit_reached`.
- `inputs_json` (a JSON object, 1 MB at most) is written to its own file and the script reads it as `inputs`. The
  reply carries the script's `result` as `result_json` (256 KB at most), or its failure as `script_error` with the line
  number first. Both come back apart from stdout and stderr.
- The caller sends the tenant and user ids of the run. Only LLM Pipeline calls it, after checking that the Workspace API
  signed the request for a running automation.

## Capacity

Settings and defaults are in `deploy/docker/HOSTING.md`, "Capacity and limits". `app/capacity_ee.py` holds the queue and
limits; all of it is in memory, so there is one `sandbox-api` per Docker host and a restart resets the counts.

- A new sandbox waits its turn (first come, first served) until fewer than `SANDBOX_MAX_LIVE` exist and the host has
  1 GB free above the reserve. To get there the least recently used sandbox with no call for 90 s, never one holding its
  lock, is removed (only one per request when memory is what is short). After `SANDBOX_QUEUE_WAIT_S` it is `429 limit_reached`.
- A run takes one of `SANDBOX_MAX_RUNNING` slots, waiting the same way. A workspace at `SANDBOX_WORKSPACE_MAX_RUNNING` is
  passed over by the queue and, if it times out, gets `429 workspace_runs`.
- `429 runs_per_minute` (per person) and `429 workspace_daily_seconds` answer at once, both on a run and before a
  sandbox is started or cleared. Their `message` names the limit and is shown to people as it is.
- `GET /metrics` (with the token) is the Prometheus page; it carries no person or workspace.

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
code, error, timing and produced file names (none for an automation run, because a script can name a file after an input
value). It holds no stdout or stderr. The Workspace API adds the tenant, user, receive
time and code hash. LLMPipeline posts it under the signed-in user's token plus a short-lived token it signs, so the sandbox
service writes no audit files and holds no database credential. A summary line of counters is logged
every minute.

## Develop

```
pip install -r requirements-dev.txt
python -m pytest
```

Tests use a fake runtime; real isolation is checked by `tests/sandbox/` on a Docker host.
