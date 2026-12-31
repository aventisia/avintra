# Voice sessions

This feature runs one LiveKit voice call against a published or draft `VoiceAgent`
flow. A browser, a phone caller, or an anonymous widget visitor joins a LiveKit
room; the `voice_agent` worker turns caller speech into a conversation turn
through the existing LangGraph chat engine and speaks the answer back.

## Architecture

```
Browser ── LiveKit WebRTC ──> LiveKit room <── voice_agent worker
   │                                │              │
   │ data events (avintra.voice)    │              ├─ pipeline: Silero VAD / LiveKit turn handling
   └────────────────────────────────┘              │    ├─ STT: LiteLLM provider, one WAV per utterance
                                                   │    ├─ VoiceChatBridge -> LangGraph chat engine
                                                   │    │    (persona, KB, skills, tools, memory, history)
                                                   │    └─ TTS: LiteLLM provider, sentence by sentence
                                                   └─ realtime: provider plugin (OpenAI, Azure, Gemini)
                                                        (speech-to-speech, provider turn detection)
WorkspaceAPIs ── settings + conversation row ──> WorkspaceDb
       │
       └── POST /api/v2/voice/sessions ──> llmpipeline ──> LiveKit API
                                              (room, dispatch, caller token)
```

- **WorkspaceAPIs** owns the authenticated bootstrap. `POST /api/assist/voice/sessions`
  resolves the safe settings, creates the `run_Conversations` row with
  `Channel = Voice`, and proxies the session request to llmpipeline with the
  caller's bearer token.
- **llmpipeline** is the only service that holds LiveKit API credentials. It
  creates the room and agent dispatch, mints the caller token, and serves the
  worker's settings requests through WorkspaceAPIs.
- **voice_agent** is a LiveKit Agents worker hosted by llmpipeline. It starts in
  the API event loop when LiveKit is configured, validates its job binding,
  fetches the resolved settings, and runs the caller-bound session. It never
  receives the browser token or a provider secret.
- The chat engine remains the single owner of conversation history, tool
  execution, KB retrieval, skills, and memory for pipeline agents. The voice
  runtime is an adapter around it. Realtime agents run a provider
  speech-to-speech model instead and do not call the chat engine.
- **Channels** share the one session path. Studio and Workspace start it as a
  signed-in user, the widget starts it anonymously through an agent-scoped API
  key, and the phone starts it from the Twilio webhook. The caller-side media
  gateway in `app/features/voice_telephony` joins the phone audio to the room as
  the caller, so tools, knowledge, memory, and metering run unchanged.

A VoiceAgent may configure up to 10 manager agents. Every handover, in either
direction, asks the caller first and switches only on a clear yes; unclear
answers are asked again at most twice, and a request expires after 15 minutes. A
handover swaps the persona, tools, knowledge base, skills, memory, variables,
pronunciations, and optionally the engine, provider, model, credential, and voice
without restarting the room, recording, or consent. Every assistant event and
persisted row carries the active `{ id, name, versionId, role, depth }` identity,
and history dividers come from the turn that handed over. The switch matrix,
identity contract, and failure behavior live in `voice_agent/README.md`.

## Starting a session

1. The caller opens `POST /api/assist/voice/sessions` with
   `{ "flowVersionId": "<uuid>", "mode": "test" | "live" }` and a normal platform
   bearer token.
2. `test` resolves the current draft; `live` requires a published, non-archived
   version. Both persist their conversation and messages.
3. WorkspaceAPIs creates the conversation row and calls llmpipeline
   `POST /api/v2/voice/sessions` with the same bearer token and the caller's
   `X-Env-Type` / `X-Space-Id`.
4. llmpipeline verifies that the conversation belongs to the caller (same tenant,
   user, space, and flow version, `Voice` channel, still `Active`) and returns 404
   otherwise; a finished conversation cannot be replayed to start a new room. It
   then creates a room named `voice-<conversationId>`, dispatches the configured
   agent name with the binding metadata, and returns the response below. A
   repeated start for the same conversation reuses the room and its pending or
   running worker instead of dispatching a second one:

   ```json
   {
     "room_name": "voice-…",
     "server_url": "ws://localhost:7880",
     "client_token": "<LiveKit JWT>",
     "expires_in": 3600,
     "conversation_id": "…",
     "agent_name": "avintra-voice-agent",
     "mode": "test"
   }
   ```

5. The caller joins the room with `server_url` and `client_token`. The worker
   waits up to 30 seconds for the participant identity `user-<userId>` before
   starting audio; if the caller never arrives, the worker deletes the room and
   marks the conversation `Failed`.

All entry points use that one request. `voice_source` tags the row with its
channel, and an optional `variables` object overrides the agent variables that
the published version declares, at most 20 entries with 100-character keys and
500-character values, and 4096 characters of payload. The
dispatch metadata carries both; the worker rejects an unknown source or a
malformed variable set, and sends the variables on the settings request as
`X-Voice-Variables`. WorkspaceAPIs re-validates them against the flow version and
fills the declared defaults for anything missing.

| `voice_source` | Entry point | Conversation owner |
| --- | --- | --- |
| `Studio` | `POST /api/assist/voice/sessions` (`test` or `live`) | signed-in caller |
| `PhoneInbound` | `POST /api/assist/voice/telephony/inbound` from Twilio | mapped number's creator |
| `PhoneOutbound` | `POST /api/assist/voice/telephony/calls` | calling user |
| `Widget` | `POST /api/assist/voice/widget/sessions` (anonymous, `X-API-KEY`) | API key's creator |

The phone and widget paths, their origin and key checks, and their rate limits
are documented in the WorkspaceAPIs feature READMEs for `VoiceTelephony` and
`VoiceWidget`.

A user may hold at most 5 active voice conversations and a tenant at most 25.
WorkspaceAPIs counts the `Voice` conversations with `Status = Active` and a heartbeat within
the last three minutes; a create beyond either cap returns 429. A crashed call
stops blocking after three minutes because its heartbeat stops, and a create
that is cancelled or cannot reach llmpipeline marks its row `Failed` right away.
The count spans every space of the user, so switching spaces does not raise the
cap. Both checks run under one per-tenant lock. Raise
`MAX_ACTIVE_VOICE_SESSIONS_PER_USER` (default 5) or
`MAX_ACTIVE_VOICE_SESSIONS_PER_TENANT` (default 25) in WorkspaceAPIs only for a
load test.

WorkspaceAPIs adds the resolved `noiseCancellation` mode (`none`, `auto`, or `standard`)
to its session response, and the browser client picks its capture constraints from it;
see [Noise cancellation](#noise-cancellation).

## Realtime engine

A realtime agent skips the pipeline: the worker opens a provider
speech-to-speech session through a LiveKit plugin, and that model transcribes,
answers, and speaks in one loop. The worker still owns the room, the stable
events, and clean shutdown.

- Providers: `openai`, `azure`, and `gemini` (Studio saves Gemini as
  `googlegemini`). Realtime is BYOK only; the credential resolves through the
  same path as the pipeline. The full matrix is in
  `apis/llmpipeline/voice_agent/README.md`.
- The persona, spoken-style guidance, and configured skill instructions become
  the agent instructions; the knowledge-search directive is added when a
  knowledge base is configured. An AI-first introduction is spoken with
  `generate_reply`, so the model delivers it naturally instead of reading a
  fixed string. The spoken introduction is published as an assistant
  `transcript.final`, so the caller sees the text that was actually spoken.
- Captions: caller transcripts come from `user_input_transcribed`; assistant
  transcripts come from `conversation_item_added`. Each assistant response also
  publishes a `timing` turn event with the provider's `ttft_ms` / `duration_ms`.
- Realtime uses the provider's own turn detection and interruption handling; the
  worker does not configure audio VAD for it. OpenAI, Azure, and Gemini turn
  detection can be tuned through `VOICE_REALTIME_TURN_DETECTION`; see
  `apis/llmpipeline/voice_agent/README.md` for the profiles.
- Realtime calls persist finalized caller and assistant items, seed the model
  with the conversation history (capped by `memory.maxShortTermTurns`) on live
  calls, and post BYOK usage from `RealtimeModelMetrics`. Test calls persist
  messages and timing too, but start without prior history. Realtime tools run
  only actions configured for automatic approval, and knowledge search is on
  demand; memory summarization lands in a later phase. The conversation status
  is written on close.
- Noise cancellation works as in the pipeline engine; see
  [Noise cancellation](#noise-cancellation).

## Call control and silence timeouts

Both engines expose AI-invoked tools `hold_call(duration_seconds: int | None =
None)` and `end_call()`. Caller phrases are never matched as commands: the model
decides from context whether to invoke a tool, and the runtime applies the
effect only after a tool call completes with status `success`. Each invocation
publishes `tool.call` with the call id, name, and arguments; the completion
event adds `status`, `content`, and `duration_ms`. Both live captions and
persisted history show the invocation and its execution status.

| Tool call | Effect |
| --- | --- |
| `end_call()` succeeds | Ends the call after the agent's goodbye, with reason `agent_ended_call`, code `1000`, and conversation status `Completed`. Works while held too and releases the hold first. If the caller talks over the goodbye, the pending hang-up is cancelled. |
| `hold_call()` succeeds without `duration_seconds` | Mutes agent audio and interrupts current speech until the caller speaks again. |
| `hold_call(duration_seconds=N)` succeeds | Mutes the agent for `N` seconds (capped at one hour), then restores audio and speaks a short resume notice. |
| Any caller speech during a hold | Cancels the hold timer, restores audio, and the utterance is answered normally. |
| Failed or running tool completion | Ignored by the runtime; no hold or end is applied. |

There is no separate resume tool. Two 30-second timers close abandoned calls
with the conversation marked `Completed`:

- `inactivity`: neither caller nor agent produced audio or a transcript for 30
  seconds. A long agent answer is not cut off because agent speech suspends the
  timer.
- `no_response`: the caller finished a turn and the agent produced no speech or
  transcript for 30 seconds. The timer starts after the caller stops speaking,
  not on a streaming final transcript that arrives mid-turn. A long tool call
  does not pause this timer.

Both holds suspend the two timers, and resuming restarts the 30-second checks.
Both call-control tools are ignored while the recording consent prompt awaits an
answer, so the consent re-ask is not muted and consent does not expire unheard.
While a human transfer is dialing or a person handles the call, call-control
tool calls and both timeouts stay off and the existing human-handoff flow and
its time limits apply. Hold and timeout state adds no new event type:
`tool.call` reports the AI's invocations and completions, and `session.closed`
carries the close reasons with normal close code `1000`. Realtime holds mute
the agent's audio output and interrupt current speech; the provider may keep
generating audio, so stopping provider-side generation or billing is not
guaranteed.

## Noise cancellation

| Mode | Behaviour |
| --- | --- |
| `none` | Browser capture processing is turned off. |
| `auto` | Browser noise suppression, echo cancellation, and auto gain control. Suppression removes steady noise such as a fan, not voices, videos, or music. |
| `standard` | The worker keeps only the caller's voice with [VoxLock](https://github.com/arbazsiddiqui/voxlock) (Apache-2.0, on the CPU) before turn detection and speech-to-text, for both engines. Browser noise suppression is off so speech is not filtered twice. |
| `telephony` | Not implemented; rejected at publish and not offered in the Studio builder. |

`VoiceAgentGraphHelpers.AllowedNoiseCancellationModes` is the publish guard, and
`voice_agent/noise_cancellation.py` owns the `standard` filter:

- **Start-up:** audio passes unfiltered until VoxLock has heard one voice stand out,
  usually the first 4 to 6 seconds of caller speech. It then adds about 130 ms of delay.
- **Following the caller:** the first voice may be a video playing in the room, so
  `voice_agent/caller_voice.py` moves the lock to a voice at least 4 dB louder once it has
  held for about 3 seconds. Audio passes unfiltered for a moment while it switches.
- **Phone calls are never filtered.** VoxLock's own benchmark data shows a higher word
  error rate than unprocessed audio on ordinary phone calls. Compare providers on
  recorded phone calls before adding `telephony`.
- **Host limit:** a filtered call uses over half a CPU core, so at most
  `VOICE_NOISE_CANCELLATION_MAX_CALLS` run at once on a host. A call past the limit, or
  one whose model cannot load within 5 seconds, runs unfiltered with a warning in the log.
- **Reported state:** the connection `timing` event carries `noiseCancellation` as
  `standard` when the filter started or `none` when it did not. After that,
  `noise_cancellation.state` reports `learning`, `on`, or `behind` (the host is too busy, so
  audio is mostly unfiltered) as it changes, checked every 5 seconds. The Studio test call
  shows it; call history still shows the configured mode.
- **Recordings** hold the unfiltered caller audio, because the recorder reads the room directly.
- **Known limits:** a background voice about as loud as the caller cannot be told apart
  from them, someone clearly louder at the microphone takes the lock, two similar voices
  are separated poorly, and VoxLock is benchmarked only in English.

The Docker image downloads the model at build time. A local worker downloads it (74 MB)
on the first `standard` call, which may run unfiltered; `python -m voxlock download`
fetches it ahead of time.

## Authentication and session claims

The platform bearer token is validated by both APIs. The caller token is a
LiveKit JWT with identity `user-<userId>`, the caller's username, a one-hour TTL,
and only `roomJoin`, `room`, `canPublish`, `canSubscribe`, and
`canPublishData` grants. It has no room-create or room-admin grant.

For each dispatch, llmpipeline also mints a short-lived worker credential
(HS512, 300 seconds, scope `voice-worker`). It carries the caller's platform
identity (`uid`, `tntid`, `uname`, `email`, space, environment) plus the session
binding (`flow_version_id`, `flow_id`, `conversation_id`, `room_name`, `mode`).
The dispatch metadata repeats that binding and embeds the credential. The worker
rejects the job before any provider call unless:

- the metadata version and all required fields are valid;
- the credential signature, issuer/audience, scope, and expiry are valid;
- every duplicated metadata claim matches the credential;
- the job's agent name matches `LIVEKIT_AGENT_NAME`;
- the job arrives in the room named by the credential.

The worker then fetches
`GET /api/assist/voice/settings/<flowVersionId>?mode=<mode>` with the worker
credential and rejects the job unless `flowVersionId` and `flowId` match and the
resolved `engineMode` is `pipeline` or `realtime`. The settings endpoint answers
a worker credential only for the mode its dispatcher bound it to, so a live
session cannot read a draft. A realtime provider that the worker does not wire
is rejected before any provider client is constructed; the provider matrix lives
in `apis/llmpipeline/voice_agent/README.md`.

## Local start order

From the checkout or worktree root:

```sh
scripts/initial-setup.sh                              # initial-setup.ps1 on Windows: env files and dependencies
dekit up                                              # LiveKit, WorkspaceAPIs, llmpipeline, database-backed services
```

LiveKit runs in Docker as the dekit service `livekit` (ports 7880/tcp for HTTP and WebSocket
signaling, 7881/tcp and 7882/udp for WebRTC). `llmpipeline_apis` starts the
voice worker automatically once a LiveKit URL (`LIVEKIT_WS_URL` or
`LIVEKIT_HTTP_URL`), `LIVEKIT_API_KEY`, and `LIVEKIT_API_SECRET` are set, and
stops it with the API. No separate worker service is needed.

In `apis/llmpipeline/.env.local` set the dev key pair that matches the LiveKit
server, and point the worker at the local WorkspaceAPIs when the local stack is
not reached through nginx:

```sh
LIVEKIT_WS_URL=ws://localhost:7880
LIVEKIT_HTTP_URL=http://localhost:7880
LIVEKIT_API_KEY=devkey
LIVEKIT_API_SECRET=secret
LIVEKIT_AGENT_NAME=avintra-voice-agent

# Direct local APIs (the default builds https://<APP_BASE_URL>/workspace/api instead;
# local bypasses nginx, so the path is /api, not /workspace/api)
WORKSPACE_API_URL=https://localhost:4001/api
```

Only llmpipeline and the worker need the `LIVEKIT_*` values. WorkspaceAPIs
reaches llmpipeline through its existing `LLMPIPELINE_API_BASE_URL`; it never
holds a LiveKit credential.

Restart `llmpipeline_apis` after changing `.env.local`.

### LiveKit Cloud

The same worker runs against LiveKit Cloud; only the URL pair and key pair change.
Setting one URL derives the other, so the cloud project's WebSocket URL is enough:

```sh
LIVEKIT_WS_URL=wss://<project>.livekit.cloud
LIVEKIT_API_KEY=<cloud key>
LIVEKIT_API_SECRET=<cloud secret>
```

Production sets these in the process environment, not `.env.local`, which loads only
when `ENV=local`; `DEVELOPMENT.md` lists the outbound rules voice media needs.
Clients join `wss://<project>.livekit.cloud` directly; do not run `deploy/livekit`
in production.

## Environment variables

| Variable | Used by | Purpose |
| --- | --- | --- |
| `LIVEKIT_HTTP_URL` | llmpipeline, worker | Server-side LiveKit URL: rooms, dispatch, and the worker's registration (as `ws://`/`wss://`). Set it to an internal address, such as `http://livekit:7880` in Docker, so the worker joins the server that hosts the rooms. Derived from `LIVEKIT_WS_URL` when unset. |
| `LIVEKIT_WS_URL` | llmpipeline | WebSocket URL returned to the caller; derived from `LIVEKIT_HTTP_URL` when unset. |
| `LIVEKIT_API_KEY` / `LIVEKIT_API_SECRET` | llmpipeline, worker | LiveKit API credentials. Never expose these to the browser. |
| `LIVEKIT_AGENT_NAME` | llmpipeline, worker | Dispatch/registration name; defaults to `avintra-voice-agent`. |
| `LIVEKIT_NUM_IDLE_PROCESSES` | worker | Warm job processes kept ready; defaults to `2`. Each one holds its full RSS. |
| `LIVEKIT_JOB_MEMORY_WARN_MB` / `LIVEKIT_JOB_MEMORY_LIMIT_MB` | worker | Per-job memory warning and hard kill threshold; the limit defaults to `0` (off). |
| `VOICE_NOISE_CANCELLATION_MAX_CALLS` | worker | Calls per host that may run `standard` noise cancellation at once; defaults to half the host's CPUs, at least `1`. `0` turns it off. |
| `VOICE_REALTIME_TURN_DETECTION` | worker | Realtime provider turn detection: `server_300` (default), `semantic_high`, or `default`. Roll back to `default` if the benchmark shows false end-of-turn regressions. |
| `APP_BASE_URL` | llmpipeline, worker | Default WorkspaceAPIs host and worker-token issuer/audience. |
| `WORKSPACE_API_URL` | worker | WorkspaceAPIs base including its `/api` path; defaults to `WORKSPACE_API_BASE_URL` + `/api`, then `https://<APP_BASE_URL>/workspace/api`. |
| `JWT_SECRET_KEY` | llmpipeline, worker | Signs the short-lived worker credential. |
| `SSL_VERIFY` | worker | Set `false` only for a local self-signed WorkspaceAPIs certificate. |
| `POSTGRESQL_WORKSPACE_DB_NAME` | worker | Workspace database holding conversations and messages. |
| `MAX_ACTIVE_VOICE_SESSIONS_PER_USER` | WorkspaceAPIs | Concurrent active calls one user may hold; defaults to `5`. Raise only for a load test. |
| `MAX_ACTIVE_VOICE_SESSIONS_PER_TENANT` | WorkspaceAPIs | Concurrent active calls one tenant may hold; defaults to `25`. Raise only for a load test. |
| `VOICE_PHONE_CALLS_PER_TENANT_PER_HOUR` | WorkspaceAPIs | Phone starts per tenant per rolling hour; defaults to `60`. |
| `VOICE_PHONE_CALLS_PER_USER_PER_HOUR` | WorkspaceAPIs | Inbound caller and outbound starts per user per rolling hour; defaults to `10`. |
| `VOICE_WIDGET_SESSIONS_PER_KEY_PER_HOUR` | WorkspaceAPIs | Widget starts per API key per rolling hour; defaults to `30`. |
| `VOICE_WIDGET_SESSIONS_PER_TENANT_PER_HOUR` | WorkspaceAPIs | Widget starts per tenant per rolling hour; defaults to `120`. |
| `KB_CONTEXT_CACHE_TTL_SECONDS` / `KB_CONTEXT_CACHE_MAX_ENTRIES` | worker | Knowledge-base context cache; defaults to `600` seconds and `256` entries. `0` disables it. |
| Provider keys / BYOK credential names | llmpipeline | Resolved by the existing LiteLLM STT/TTS/LLM providers; no separate voice provider configuration. |

## Event and error contract

The worker publishes JSON events on the LiveKit data topic `avintra.voice`.
Every event carries `type`, `conversationId`, and `timestamp`.

| Type | Fields | Meaning |
| --- | --- | --- |
| `session.state` | `state`, `previousState` | Stable state: `connecting`, `idle`, `listening`, `processing`, `speaking`. |
| `transcript.final` | `role`, `text`, `turnId` (pipeline assistant only) | One final caller or assistant transcript. Realtime assistant transcripts carry no `turnId` yet. |
| `transcript.interim` | `role`, `text` | Live caller caption from a streaming STT; replaced by the final transcript. |
| `timing` | `stage`, `durationMs`, and turn fields | `stage = "connection"` once the agent is ready, with `voice_connection_timing` and, for a `standard` agent, `noiseCancellation`; `stage = "session"` at close; or `stage = "turn"` with `turnId`, `interrupted`, and `voice_turn_timing`. Realtime turn events carry no `turnId` yet. |
| `tool.call` | `tool`, `turnId` | One engine tool invocation or completion reported for the turn. `tool` carries `tool_call_id`, `name`, and `args`; completion frames add `content`, `status`, and (realtime) `duration_ms`. |
| `skill.call` | `skill`, `turnId` | One configured skill active for the call; emitted when the session starts. |
| `error` | `code`, `message`, `retryable`, `turnId` | A non-silent failure report; the session may continue. |
| `session.closed` | `reason`, `code` | Terminal close with a close code. |

Pipeline `voice_turn_timing` contains `stt_ms`, `llm_first_token_ms`,
`tts_first_audio_ms`, `turn_total_ms`, `endpointing_ms` (caller stopped to final
transcript), and `caller_to_speaking_ms` (caller stopped to first audio). Realtime
leaves `stt_ms`, `llm_first_token_ms`, and `turn_total_ms` `null`, fills
`tts_first_audio_ms` and `caller_to_speaking_ms` from caller speech end to the
agent's first `speaking` state, fills `endpointing_ms` from caller speech end to
the final transcript, and adds `ttft_ms` and `duration_ms` from
`RealtimeModelMetrics`. A failed or interrupted turn can leave individual fields
`null`.

Every payload also carries `engine` (`pipeline` or `realtime`) and `reference`:
`speech_end` when the caller-stop mark exists, `transcript` when only the final
transcript does, and `null` otherwise. A transcript-referenced turn puts its
first-audio number in `transcript_to_speaking_ms` and leaves
`caller_to_speaking_ms` and `tts_first_audio_ms` `null`, so the two are never
averaged. Report caller latency from `speech_end` rows only.

Error codes come from `voice_agent/contracts.py`:

| Code | Close | Meaning |
| --- | --- | --- |
| `invalid_config` | `4400` | A required provider/model setting is missing. |
| `unsupported_provider` | `4400` | The realtime provider has no wired LiveKit plugin. |
| `credentials_unavailable` | `4403` | BYOK is enabled but the credential name is missing or unresolvable. |
| `upstream_error` | `1011` | Provider, join, or runtime failure. `retryable` is currently `false`. |

A normal caller disconnect, successful `end_call` tool (`agent_ended_call`),
silence timeout (`inactivity` or `no_response`), job shutdown, or completed task
closes with `1000`. Provider failures are reported as `error` events and a `1011` close;
a missing provider configuration closes before the worker connects. A rejected
job (invalid metadata, expired credential, unreachable settings) emits no room
events because the worker never joins.

## Persistence and cleanup

- WorkspaceAPIs creates `run_Conversations` before dispatch with
  `Channel = Voice`, `FlowVersionId`, `UserId`, and `Status = Active`.
- Sessions persist messages: the chat engine writes pipeline turns, and the
  realtime worker writes finalized caller, assistant, and tool items. Pipeline
  turn timing is merged into the latest assistant UI transcript row's metadata as
  `voice_turn_timing`; realtime timing stays in the assistant message metadata.
  `test` and `live` sessions share this path.
- On normal disconnect, job shutdown, successful `end_call` (`agent_ended_call`),
  `inactivity`, or `no_response` the worker writes `Completed`, closes the agent
  session, flushes queued events, publishes `session.closed`, and deletes the
  LiveKit room; teardown continues best-effort and idempotently. Configuration
  errors, join failures, and runtime errors write `Failed`.
- The caller join is bounded. If the worker joins the room but never sees
  `user-<userId>`, it waits `CALLER_JOIN_TIMEOUT_SECONDS` (30 seconds), publishes
  an `error` and `session.closed`, deletes the room, and writes `Failed`, so the
  agent participant cannot keep an abandoned room open.
- If the caller leaves after joining but before the agent session starts, the
  worker skips or cancels the pending start, deletes the room, and writes
  `Completed` with reason `participant_disconnected`. `RoomIO` waits for a linked
  participant without a timeout, so the worker races that wait against the
  disconnect.
- The terminal status is written once even if several disconnect/error callbacks
  fire. Room deletion is also attempted on every failure path.
- After the terminal status, the worker merges how the call ended into
  `metadata.voice_history.end` on the conversation's hidden session row:
  `reason` and `endedAt` first, then `usage` (`inputTokens`, `outputTokens`,
  `isPartial`, `models`) for realtime replies once their usage is flushed. Standard
  replies keep tokens in their own `usage_metadata` and the model in
  `response_metadata`. Each write is limited to
  `RECORD_END_TIMEOUT_SECONDS` (5 seconds) and never fails the teardown. It does
  not depend on who wrote the status, so it also covers a browser hang-up. The
  reconciler writes `connection_lost` with the last heartbeat as `endedAt`.
- When the agent's `analysis` settings are on, the same row gets
  `metadata.voice_history.analysis`: `pending` with the end reason, then `completed`
  with the results or `failed` with `analysis_failed`, `no_conversation`, or
  `redaction_failed` (`voice_agent/call_analysis.py`). It runs as a LiveKit shutdown
  callback, because LiveKit cancels the entrypoint 15 seconds after the room is
  gone, even mid-teardown. It needs only the saved transcript, so a slow recording
  does not stop it; a teardown cut off before the transcript was written stores
  `analysis_failed`. It reads only saved rows, sends none of them while any is
  hidden by redaction or redaction is on without a model, makes at most two attempts
  of 70 seconds so it fits in the worker token's 5-minute grace, and is charged as
  `VoiceCallAnalysis`. WorkspaceAPIs reads a `pending` marker older than 10 minutes
  as failed.
- The browser also ends the row through
  `POST /assist/voice/sessions/{conversationId}/end` on hang-up, start timeout,
  failed join, or dispose. WorkspaceAPIs marks it `Completed` at once, so a
  dispatch that never got a worker cannot hold the per-user cap for the sweep
  window.
- Teardown is bounded by `FINISH_TIMEOUT_SECONDS` (120 seconds), and the terminal
  status is persisted before the slow provider/room closes. A close that never
  returns therefore cannot hold a worker job process and starve later dispatches.
  A timed-out teardown retries room deletion best-effort, itself bounded by
  `DELETE_ROOM_TIMEOUT_SECONDS` (5 seconds).
- A call is capped at `MAX_CALL_DURATION_SECONDS` (1 hour, aligned to the caller
  token TTL). The worker closes it with reason `max_duration`, writes
  `Completed`, and deletes the room.
- While a call is live, the worker refreshes the conversation's
  `LastModifiedOn` every `USAGE_FLUSH_INTERVAL_SECONDS` (60 seconds). A quiet
  call is therefore never mistaken for a dead one.
- llmpipeline runs a reconciler every `VOICE_RECONCILE_INTERVAL_SECONDS`
  (300 seconds). It marks `Voice` conversations that are still `Active` with a
  heartbeat older than `VOICE_HEARTBEAT_STALE_SECONDS` (600 seconds) as
  `Failed`, which covers a dispatch or worker that dies without running
  teardown. Several replicas may run the sweep; the update is idempotent.
- llmpipeline supervises its worker: an unexpected `run()` exit is restarted
  after a 5 s to 60 s capped backoff, and a requested shutdown never restarts.
- If the API accepts a dispatch but no worker ever picks it up, no worker
  lifecycle runs; the reconciler marks the row `Failed` within about 15 minutes
  (10 minutes stale plus the 5-minute sweep). LiveKit reclaims the room on its
  own timers (20 seconds after the last participant leaves, 120 seconds if
  nobody ever joins). Check the worker registration when a session has no agent
  participant.

## Transcript webhook

When a VoiceAgent enables its transcript webhook, one best-effort
`transcript.ready` notification is delivered at session end. After the worker
flushes the transcript and redaction, it sends a worker-authenticated
`POST /assist/voice/conversations/{conversationId}/transcript-webhook`
(5 s timeout, errors swallowed so teardown is never interrupted; the trigger is
guarded to run at most once and the outer teardown `finally` also covers a
timed-out `_finish`). There is no delivery table or diagnostics endpoint;
failures are logged with the conversation id and target host only.

WorkspaceAPIs owns the single dispatch; llmpipeline composes the deterministic
metadata event and delivers it:

- `POST /api/chat/conversations/{conversationId}/transcript-webhook` receives a
  machine JWT from WorkspaceAPIs plus the URL, optional signing secret, agent
  identity, `mode`, `ended_at`, and stable idempotency key. It answers
  `{"accepted": true}` and delivers in the background, so call teardown never
  waits for the receiver.
- The event carries call metadata only, never transcript content:
  `event: "transcript.ready"`, `phase: "final"`, `final: true`,
  `conversation_id`, derived `room_name` (`voice-<conversationId>`), `call_type`
  (`studio`, `phone_inbound`, `phone_outbound`, or `widget`), `agent` identity
  (`id`, `name`, `versionId`), `mode` (`test` for test calls, `live` for live
  calls), `created_at`, and `ended_at`. Only the owned conversation row is read;
  messages and redaction are not loaded, and there is no transcript URL.
- The URL must be `https`. Every request disables redirects and validates that
  the URL resolves only to public addresses. Private targets and 3xx responses
  are blocked (`blocked_target` / `redirect_blocked`).
- Temporary failures (408, 429, 5xx, timeout, transport) are attempted up to
  three times, 0.5 s and 1.5 s apart, with the same idempotency key and body.
  Other 4xx responses, redirects, and blocked URLs are not retried.
- WorkspaceAPIs reads the flow's optional signing secret (minimum 16 characters
  when set) and passes it with the delivery request. When no secret is
  configured the delivery is sent unsigned.

Delivery headers (the idempotency key is stable per conversation):

| Header | Value |
| --- | --- |
| `X-Avintra-Event` | `transcript.ready` |
| `X-Avintra-Delivery-Id` | One unique hex delivery identifier per request |
| `X-Avintra-Idempotency-Key` | `voice-transcript-<conversationId>` |
| `X-Avintra-Signature` | `t=<unix seconds>,v1=<hex>` HMAC-SHA256 over `<timestamp>.<raw body>`; absent unsigned |

A configured signing secret is used exactly as supplied, including surrounding
whitespace; an empty secret sends no signature header. Receivers must verify the
raw request bytes before parsing JSON, reject stale timestamps parsed from `t`
(for example older than 5 minutes), and deduplicate on the idempotency key.
Secrets, headers, bodies, transcripts, and full URLs are never logged; the
event carries metadata only, never transcript content.

## Metering

- Realtime: `RealtimeUsageRecorder` accumulates audio tokens (input and output)
  and provider-reported session seconds from `RealtimeModelMetrics`, then posts
  BYOK usage at session end and every `USAGE_FLUSH_INTERVAL_SECONDS` on a long
  call. It posts only when BYOK is enabled with a credential name; a failed post
  is logged and never breaks the call.
- Streaming pipeline STT: `StreamingSTTUsageRecorder` posts the `STTMetrics`
  audio seconds. The batch LiteLLM STT path posts its own usage inside the
  provider, so the two paths never double-count.
- Pipeline LLM and TTS usage stays on the existing chat and LiteLLM paths.
- `test` calls meter the same way as `live` calls.

## Testing

From `apis/llmpipeline`:

```sh
# Every voice suite (sessions, binding, STT, TTS, bridge, orchestration,
# persistence, reconciler, interaction, realtime, and the Twilio gateway)
./venv/Scripts/python.exe -m pytest tests -k voice -q

# Focused suites
./venv/Scripts/python.exe -m pytest tests/test_voice_sessions.py -q
./venv/Scripts/python.exe -m pytest tests/test_voice_worker_binding.py -q
./venv/Scripts/python.exe -m pytest tests/test_voice_stt.py tests/test_voice_tts.py -q
./venv/Scripts/python.exe -m pytest tests/test_voice_chat_bridge.py -q
./venv/Scripts/python.exe -m pytest tests/test_voice_orchestration.py -q
./venv/Scripts/python.exe -m pytest tests/test_voice_call_control.py -q
./venv/Scripts/python.exe -m pytest tests/test_voice_persistence.py -q
./venv/Scripts/python.exe -m pytest tests/test_voice_reconciler.py -q
./venv/Scripts/python.exe -m pytest tests/test_voice_realtime.py -q
./venv/Scripts/python.exe -m pytest tests/test_voice_telephony_gateway.py -q
./venv/Scripts/python.exe -m pytest tests/test_voice_latency.py -q
./venv/Scripts/python.exe -m pytest tests/test_voice_connection.py -q
```

On Linux/macOS use `./venv/bin/python`. The settings-resolution harness runs
from the repository root:

```sh
dotnet run --project shared/ExecutorLibrary.Tests
```

For a manual acceptance run, use the Bruno requests in
`tests/bruno/WorkspaceAPIs/voice-sessions/` to log in, read the settings, and
create a session. Join the returned room with the LiveKit console/CLI, then
verify the row in `run_Conversations`, its `Voice` channel and `FlowVersionId`,
and the final messages and `voice_turn_timing` metadata.

## Stress and teardown verification

`voice_agent.stress` measures concurrent-call setup and teardown against a live
stack. It creates sessions through WorkspaceAPIs, joins each room as the caller,
holds the calls, disconnects, and polls the LiveKit room list until every room
is gone. A call counts as joined only when the agent participant appears within
`--join-timeout`.

```sh
./venv/Scripts/python.exe -m voice_agent.stress \
  --flow-version-id <flow-version-id> \
  --sessions 8 --ramp 5 --hold 120 --join-timeout 120
```

`--ramp` spaces session starts; without it every session is created at once and
the result includes the worker's cold-process spawn burst. `MY_EMAIL` and
`MY_PWD` (or `--email` and `--password`) authenticate the run; the default URLs
and LiveKit dev credentials target the local stack.

Add `--abandon N` to create N extra sessions that never join. The worker's
30-second join timeout must delete each room; the run fails if any room is left
behind.

A capacity run may need the caps raised: set `MAX_ACTIVE_VOICE_SESSIONS_PER_USER`
and `MAX_ACTIVE_VOICE_SESSIONS_PER_TENANT` in
`apis/WorcBackend-legacy/WorkspaceAPIs/.env.local` to at least `--sessions` and
restart WorkspaceAPIs. The defaults are `5` and `25`.

Results below are from local `test`-mode pipeline calls (BYOK OpenAI and
ElevenLabs) on 2026-11-23, on an AMD Ryzen 5 5600H (6 cores / 12 threads),
15.3 GB RAM, Windows, with LiveKit, WorkspaceAPIs, Postgres, and llmpipeline on
the same host. Every run held its joined calls for the full hold.

| Concurrent calls | Hold | Joined | Agent join p50 / p95 (ms) | Teardown p50 / p95 (ms) | Leftover rooms |
| --- | --- | --- | --- | --- | --- |
| 3 | 5 s | 3 | 547 / 14208 | 4556 / 5062 | 0 |
| 8 | 120 s | 8 | 560 / 5355 | 4065 / 5083 | 0 |
| 10 | 120 s | 10 | 1380 / 13435 | 4076 / 6131 | 0 |
| 10 (cold repeat) | 120 s | 9 | 590 / 12039 | 4571 / 5589 | 0 |

The largest run that held every call was 10 concurrent calls for two minutes,
with all 10 joining and all 10 rooms deleted within 6.2 seconds of the callers
leaving. A cold repeat of the same size bound 9/10: the missed dispatch never
got a worker process, and its room was still reclaimed. The repeatable ceiling
from the default worker pool is therefore 8 concurrent calls on this host.

Capacity is memory-bound, not LiveKit-bound: the Agents process pool runs one
job process per call at roughly 0.5 GB RSS, so each call reserves about 0.5 GB
above the API/worker baseline. Size production workers from measured RSS instead
of copying this dev-host number.

Teardown evidence for a run: the room list is empty at the end, and the worker
log for the same window logs `ended conversation=<id>` for each call. LiveKit's
own timers are 120 seconds for a room nobody ever joined and 20 seconds after
the last participant departs, so a missed worker deletion would still be
visible long after the measured teardown percentiles.

Regression coverage lives in `tests/test_voice_orchestration.py`: a caller who
never joins must fail and delete the room, a caller who leaves while joining
must skip the agent session, and a caller who leaves during the start must
cancel it. A live no-caller check on the same stack connected the worker at
+2 seconds and logged `caller did not join` at +30 seconds; the room was gone
from the LiveKit list at +32 seconds and the conversation was `Failed`.

The BYOK ElevenLabs key on the test flow allows three concurrent TTS requests.
Calls beyond that stay connected, but some turns log
`concurrent_limit_exceeded` and lose audio; that is a provider quota, not a
session leak.

## Connection time

Pressing Start has five measurable stages. Each is logged as one
`[voice-timing]` line and the worker publishes the same numbers on the
`avintra.voice` data topic as a `timing` event with `stage=connection`:

| Stage | Source | Field |
| --- | --- | --- |
| Session creation | WorkspaceAPIs `[voice-timing] workspace session` | `total_ms` split into `settings_ms`, `db_ms`, `pipeline_ms` |
| Token issuance and room dispatch | llmpipeline `[voice-timing] session ready` | `verify_ms`, `worker_token_ms`, `room_ms`, `dispatch_ms`, `token_ms` |
| Worker dispatch to job start | worker `[voice-timing] entrypoint` and `connection` | `dispatch_wait_ms` |
| Worker room join | worker `[voice-timing] connection` | `connect_ms`, then `caller_join_ms` from job start to the caller appearing |
| Agent startup | worker `[voice-timing] connection` | `agent_start_ms`; `total_ms` is the worker's own total |

`voice_agent.connection` is the release check. It creates, joins, and waits for
the agent's `connection` event per call, prints a per-stage table, and exits
non-zero when fewer than five calls measured or the p95 total exceeds 5000 ms:

```sh
./venv/Scripts/python.exe -m voice_agent.connection \
  --flow-version-id <flow-version-id> --sessions 5
```

Results below are from local `test`-mode pipeline calls on 2026-11-25, on an AMD
Ryzen 5 5600H (6 cores / 12 threads), 15.3 GB RAM, Windows, worker pool at its
default of two idle processes, WorkspaceAPIs pointed at `http://127.0.0.1:4003`.

| Runs | Session creation | Worker dispatch | Worker room join | Caller join wait | Agent startup | Total |
| --- | --- | --- | --- | --- | --- | --- |
| 5 | 63 / 75 | 211 / 214 | 610 / 724 | 641 / 749 | 23 / 27 | 946 / 1043 |

Every value is p50 / p95 in milliseconds. The pass leaves the 5000 ms target with
most of its budget unused; the remaining cost is LiveKit's dispatch and room
join, not the application. Earlier runs on the same worker measured p95 totals
between 796 ms and 2400 ms; the 2400 ms run carried one 1.2 s first-call create
after a service restart, so expect a warm-up outlier on the first call of a run.

Run the check against a worker whose pool has finished warming. A job process
imports the whole LangGraph/LiteLLM stack before it can accept a job: importing
`voice_agent.agent` alone takes 17.7 s on this host, so the pool takes 22-27 s
after `dekit restart llmpipeline_apis` before two idle processes exist. A call
created inside that window is not served even after 120 s; wait for
`[voice-timing] job process prewarmed` twice before measuring. Each call
consumes one warm process and a replacement takes the same tens of seconds, so
`--interval` (default 25 s) must not outrun the pool. Size
`LIVEKIT_NUM_IDLE_PROCESSES` from the concurrent starts the deployment must
serve: a burst of five starts needs five idle processes and roughly 0.5 GB RSS
each, and Linux replaces them far faster than Windows.

On Windows, pointing a service at `http://localhost:<port>` when the server
listens on IPv4 only adds about 2.1 s to the first connection after an idle
period, inside the caller's Start. `LLMPIPELINE_API_BASE_URL` in
`apis/WorcBackend-legacy/WorkspaceAPIs/.env.local` therefore uses
`http://127.0.0.1:4003`; this showed up as an intermittent 2 s create p95 before
the change.

## Latency measurement

The gate is acoustic: caller speech ends (`t0`) to the first audible agent frame
at the caller (`t9`). P95 ≤ 950 ms for realtime, ≤ 1,100 ms for the pipeline.
Nothing else is the gate: provider TTFT, worker first publish, and turn
completion are attribution, not the caller's wait.

| Mark | Measured by | Field |
| --- | --- | --- |
| t0 | browser or benchmark | Last voiced caller mic sample |
| t1 | worker | `t1_vad_end_ms` — VAD reports the caller stopped (ladder origin) |
| t2 | worker | `t2_eot_ms` — end-of-turn commit |
| t3 | worker | `t3_stt_final_ms` — final speech-to-text |
| t4 | worker | `t4_llm_start_ms` — chat engine starts |
| t5 | worker | `t5_first_token_ms` — first assistant text delta |
| t6 | worker | `t6_tts_start_ms` - first successful synthesis call |
| t7 | worker | `t7_first_tts_frame_ms` — first decoded TTS frame |
| t8 | worker | `t8_first_publish_ms` — first frame pushed to the audio source |
| t9 | browser or benchmark | First non-silent agent frame |

Every persisted timing also carries `engine`, `reference`, `turn_kind` (`caller`
or `intro`) and `turn_index` (caller turns only). The AI-first introduction is
never a caller turn and never enters a caller percentile. Realtime keeps `ttft_ms`
and `duration_ms` as provider data and records t1/t2 from LiveKit's
`user_state_changed`, which excludes the provider's own turn-detection silence,
so the worker's realtime `caller_to_speaking_ms` under-reports the acoustic wait.

`caller_to_speaking_ms` and `t8` are server-side: the first agent frame handed to
the room's audio source, before network delivery and the browser's jitter buffer.
They stay below the audible wait, so the Studio strip scores the browser's "Heard"
figure whenever it has one. The strip's pipeline stages (silence wait, STT, first
token, TTS) add up to `caller_to_speaking_ms`; streaming speech-to-text turns have
no `stt_ms`, so they show one endpointing stage instead of silence plus STT.

### Browser t9

`@avplatform/voice-client` attaches a Web Audio analyser to the caller's mic and
to each agent audio track. It reports one sample per caller turn through
`VoiceSessionClientOptions.onTurnLatency`:

```ts
{ conversationId, t0ToT9Ms, t0At, t9At }
```

The sample is entirely client-side: `t0` is the last mic sample above the
threshold, `t9` the first agent sample above it after 250 ms of caller silence.
That makes `t0ToT9Ms` the audible metric, including provider turn detection,
network, and the browser jitter buffer. Worker timing remains the attribution.

From `apis/llmpipeline`, collect at least 10 measured caller turns per
configuration with a live call and print the p50/p95 table:

```sh
./venv/Scripts/python.exe -m voice_agent.latency \
  batch=<conversationId,...> streaming=<conversationId,...> realtime=<conversationId,...>
```

Batch and streaming are both `engineMode=pipeline`: batch uses any non-realtime
STT model through LiveKit's `StreamAdapter`, streaming uses `elevenlabs` with
`scribe_v2_realtime`, `openai` with `gpt-4o-transcribe` or
`gpt-4o-mini-transcribe` on the caller's own key, or `gemini` with a
`gemini-3.5-transcribe` model (mapped to the Live variant, with each caller VAD
segment sent as a Live activity because the provider's own VAD merges turns),
all via the streaming plugins. Realtime is `engineMode=realtime` with
`VOICE_REALTIME_TURN_DETECTION` set to the profile under test (unset means
`server_300`). Record the baseline with `preemptiveGeneration=true`, the shipping
value for new agents. A pipeline row with it off is a comparison run, not the
baseline.

The script prints per-stage p50/p95, a turn-1-vs-warm split, and one verdict per
configuration against its gate. `Turns` counts caller turns; `Measured` counts
the ones with an end-to-end value. It exits non-zero when a configuration has
fewer than ten measured caller turns, so a partial run is never quoted. Add
`--gate` to also exit `2` when any configuration's p95 is over its target; this
checks the server-side `caller_to_speaking_ms`, so use the benchmark below for the
audible gate.

### Benchmark

`voice_agent.benchmark` repeats the same t0→t9 measurement without a browser:
it joins the room as the caller, streams fixed 16-bit PCM WAV prompts, and
records the first non-silent agent frame after each prompt's playout:

```sh
./venv/Scripts/python.exe -m voice_agent.benchmark \
  --flow-version-id <uuid> --wav-dir local-prompts --turns 30 --out voice-openai.jsonl
```

One JSON row per turn goes to `--out`; the printed table is p50/p90/p95/mean/max
plus the first-turn split. `t9` is the client receive time, so the browser jitter
buffer is excluded; use the browser meter when that difference matters. Record
turns into a warm worker (`job process prewarmed` twice) and never include a cold
start in the sample.

`--max-p50-ms` and `--max-p95-ms` make the run a regression gate, for example
`--max-p95-ms 1100` for the pipeline. The exit code is `2` when a percentile is
over its budget, when fewer than ten turns were measured, or when any turn got no
agent audio, and `1` when no turn was measured at all. Without either flag the
run is not gated.

### Baseline matrix

Protocol: same host, region, provider keys, and agent; 30 caller turns per
configuration, 2 runs; warm worker. Report p50/p90/p95/mean/max, turn 1 vs turn
2+, and the share ≤ 500 ms and ≤ 1,000 ms.

| Configuration | Provider / model | Profile | Turns | P50 / P90 / P95 / mean / max (ms) | ≤ 1,000 ms |
| --- | --- | --- | --- | --- | --- |
| realtime | OpenAI `gpt-realtime` | `default` (rollback) | — | — | — |
| realtime | OpenAI `gpt-realtime` | `semantic_high` | — | — | — |
| realtime | OpenAI `gpt-realtime` | `server_300` | — | — | — |
| realtime | Azure realtime | `server_300` | — | — | — |
| realtime | Gemini Live | `server_300` | — | — | — |
| pipeline, streaming STT | — | — | — | — | — |

The matrix is not yet recorded on this checkout. A provider key was not available
for the implementation change that added this section, so no number here is
measured. Fill every row with the command above before quoting a latency result,
then paste the conditions beside it: date, host, network, provider and model,
turn-detection profile, and `preemptiveGeneration`.

### Turn-detection A/B

Run each OpenAI profile through the same benchmark and compare P95 and false
end-of-turn (caller speech cut off before the caller finished). Ship the lower
P95 that stays within baseline + 1 percentage point of false EoT and does not
regress barge-in; keep the env value for one release, then remove the loser.

| Profile | P50 (ms) | P95 (ms) | False EoT | Barge-in stop P95 | Result |
| --- | --- | --- | --- | --- | --- |
| `default` | — | — | — | — | pending |
| `semantic_high` | — | — | — | — | pending |
| `server_300` | — | — | — | — | pending |

The A/B result is pending because it needs live provider calls.

### Rollout

`engineMode` stays the per-agent tier switch: realtime for FAQ, booking, and
simple lookups; the pipeline for RAG- and tool-heavy agents. The realtime
turn-detection profile is deployment-wide while it is under A/B; remove the
losing profile one release after the choice. Roll back the profile if false EoT
or barge-in regresses, even when P95 improves.

## Remaining manual checks

1. Publish a realtime draft with `none` and then `auto`; both must succeed.
2. Set the draft's noise cancellation to `standard`, publish, and run a Studio test call
   with a second person talking nearby; the call must show noise cancellation as `On` and
   the captions must leave out the second voice after the first few seconds.
3. Run a Studio `test` call and a Workspace `live` call against a realtime agent
   with a BYOK OpenAI or Gemini key; confirm audio, captions, `Completed`
   status, persisted messages, and one BYOK usage row per call.
4. Run the same calls for a pipeline agent and confirm the pipeline path,
   interim captions, and `voice_turn_timing` are unchanged.
5. Run at least ten turns per configuration, record the conditions, and fill the
   benchmark table. Until then, do not quote a sub-1 s result.

## Known v1 limits

- Realtime agents apply configured skills, run `approval == "auto"` tools, and
  search knowledge on demand, but do not summarize memory yet; memory arrives in
  a later phase.
  Persistence, history seeding, and BYOK usage already work, but realtime
  assistant transcripts carry no `turnId`.
- Voice conversations have no tool-approval UI. A tool action configured for
  human approval cannot be approved during a call: the worker speaks a fallback
  and keeps the turn closed. Only automatic actions run.
- Interrupted turns are not persisted; partial assistant audio/transcript is
  discarded. `resume_false_interruption` is disabled; preemptive generation
  follows the agent setting, which defaults on for new agents.
- Turn timing is best-effort metadata. A missing assistant transcript row or a
  failed TTS call leaves timing fields unset.
- Events are live data packets, not a replay log; a UI that joins late misses
  earlier events and must load persisted messages separately.
- A worker that dies is reconciled only on the 5-minute sweep after a 10-minute
  stale cutoff, so the UI can show the call as active for up to ~15 minutes.
- The per-user active-session cap is a cost guard that spans all of the user's spaces.
  Raise `MAX_ACTIVE_VOICE_SESSIONS_PER_USER` only for a load test.
- Concurrent capacity is memory-bound: each call holds one worker job process at
  roughly 0.5 GB RSS. The measured dev-host ceiling and method are in
  [Stress and teardown verification](#stress-and-teardown-verification).
- The phone channel mixes every non-caller participant onto the one Twilio leg:
  the caller-side gateway forwards the agent, then the escalation human after
  handoff. The caller cannot separate the speakers, and post-handoff audio is
  not recorded.
- `telephony` noise cancellation is not implemented and is rejected at publish; phone
  calls run unfiltered in every mode.
