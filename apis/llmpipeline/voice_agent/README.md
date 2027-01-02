# Voice agent worker

`voice_agent` is the LiveKit Agents worker that serves one dispatched voice
call. The llmpipeline API starts it automatically in its event loop when a
LiveKit URL (`LIVEKIT_WS_URL` or `LIVEKIT_HTTP_URL`), `LIVEKIT_API_KEY`, and
`LIVEKIT_API_SECRET` are configured, and stops it with the API. The worker
registers on the WebSocket form of `LIVEKIT_HTTP_URL` when it is set, so it
joins the server that hosts the rooms even when browsers reach LiveKit through
another address (`LIVEKIT_WS_URL`). Run
`python -m voice_agent.agent dev` only to debug the worker on its own.
`agent.py` validates the job binding and fetches the resolved settings;
`session_runtime.py` joins the room, runs the configured engine, publishes the
stable event contract, and cleans up once. The dispatch metadata also carries
`voice_source` and up to 20 agent-declared `variables`; the worker rejects an
unknown source or a malformed or oversized variable set before any provider
call, then sends the variables on the settings request as `X-Voice-Variables`.
WorkspaceAPIs validates them against the flow version, fills the declared
defaults, and returns the resolved settings.

## Engines

| `engineMode` | Runtime |
| --- | --- |
| `pipeline` | Silero VAD + `stt_adapter` (LiteLLM, or ElevenLabs realtime Scribe) + `llm_adapter` (LangGraph chat engine) + `tts_adapter` (LiteLLM; ElevenLabs streams PCM from the in-process provider). |
| `realtime` | A LiveKit provider plugin that transcribes, reasons, and speaks end to end. No LiteLLM STT/TTS and no chat-engine call. |

Both engines publish the same `avintra.voice` events. Pipeline assistant
transcripts come from the chat-engine deltas plus the spoken introduction;
realtime assistant transcripts come from LiveKit's `conversation_item_added`,
which includes the spoken introduction, and caller transcripts from
`user_input_transcribed`. The spoken introduction is published and written to
conversation history once it is spoken, and only after consent resolves when a
disclosure is required. Neither engine runs chat's per-message planner: both
bind every configured tool and skill for the whole call, so a voice turn pays
no extra model call. Both engines publish each configured skill once as `skill.call` when
the call starts.

## Call control

Both engines expose two AI-invoked tools, `hold_call(duration_seconds: int | None =
None)` and `end_call()`, bound only for voice calls. The runtime acts only when
an AI tool call completes with status `success`; caller phrases are never
matched as commands, so literal words such as "hold on" or "end call" stay
ordinary conversation unless the model chooses to invoke a tool. Pipeline emits
a running `tool.call` frame and a completion frame carrying `status` and
`content`; realtime emits the same pair natively (with `duration_ms` on
completion). Both invocations and their execution status are published live and
persisted with the call history.

- **End:** a successful `end_call` tool call closes the call after the agent's
  goodbye: the worker waits for the goodbye to finish speaking (capped at 12
  seconds) and cancels the pending hang-up if the caller talks over the goodbye.
  The close reason is `agent_ended_call`, code `1000`, and the conversation is
  persisted as `Completed`. Ending releases any active hold first.
- **Hold:** a successful `hold_call` mutes the agent and interrupts current
  speech. Speech the hold cuts off was heard, so it is still transcribed and
  redacted; replies generated during the hold are dropped. Omitting
  `duration_seconds` holds until the caller speaks; a positive
  duration holds for that many seconds, capped at one hour, then restores audio
  and speaks a short resume notice. During either hold the first caller speech
  cancels the hold timer, restores audio, and continues the conversation. Only a
  new speech start counts, because the transcript of the hold request can arrive
  after the hold begins. There is no separate resume tool. Both hold and end tool calls are ignored while the
  recording consent prompt is still awaiting an answer, so the consent re-ask is
  never muted or allowed to expire unheard.
- **Silence timeouts:** 30 seconds with no caller or agent audio/transcript ends
  the call with reason `inactivity`; 30 seconds after a caller turn with no
  agent speech or transcript ends it with reason `no_response`. Both persist
  `Completed` and close normally. The no-response timer starts only after the
  caller stops speaking, not on a streaming final transcript that arrives
  mid-turn. A long agent answer or speech keeps the inactivity timer from
  firing; a slow tool does not pause the no-response timer. Holds suspend both
  timeouts.
- **Person handoff:** while a human transfer is dialing or `PassiveAgent` owns
  the call, call-control tool calls and both timeouts stay off and the existing
  human-handoff flow and its time limits apply.
- **Teardown:** repeated tool call events for the same call id are no-ops, and
  closing a held call cancels its hold timer. Teardown steps are best-effort and
  idempotent, so a failed agent session close or provider flush still expands to
  room deletion and the final conversation status; a failed room deletion is not
  marked done and is retried at the end of teardown. Realtime holds mute
  `AgentSession.output` and interrupt playback; provider-side generation or
  billing is not stopped. Both engines apply the tools without `StopResponse`
  when a realtime provider answers turns itself, relying on muting and the
  interrupt instead.

## Manager handover

A voice flow may select up to 10 manager agents. The registry is flat: every
selected agent is a peer, so any agent may hand over to any other agent, and a
manager may hand back to the primary. Every agent response carries
`{ id, name, versionId, role, depth }`: `id` is the agent's `flowId`,
`versionId` its published `flowVersionId`, `role` is `primary` or `manager`, and
`depth` is `0` for the primary and `1`–`10` for a manager in configuration
order. Pipeline rows and the realtime transcript writer persist it as
`metadata.agent`; `transcript.final` assistant events carry it live, and the
caller's events do not.

`ManagerHandover` owns the active agent and merges each manager's full published
settings over the primary. A switch never happens on the delegate tool call: the
tool records a `PendingHandover` (target, reason, question) and asks the caller
for permission, and only a short, unambiguous yes resolves it. No, unclear (asked
twice at most), expired (15 minutes), or interrupted requests never switch, and
human escalation clears the request. Realtime resolves a decline from the
caller's interim transcript, so the current agent's own reply to it stays
audible instead of being cut off. `handover.started` fires after yes,
`handover.completed` once the manager is live, and `handover.failed` with a code
and message when validation, resource build, or the switch fails. The same
request ID goes on all three events, the `handover` frame, and the persisted
divider. `agent.state` publishes the active identity at session start and after
each successful handover. A failed handover keeps the current agent and speaks
the existing apology.

The active agent may ask the caller about any other agent in the registry: the
primary about any manager, and a manager about the other managers or the primary.
The manager's engine, provider, model, credential, voice, persona, tools,
knowledge base, skills, memory, variables, and pronunciations all switch with it.
Managers without engine keys keep the primary's engine.

Every confirmed switch creates one greeting activation for the destination
agent. `handover.completed` is emitted at commit, then the destination greets
once from its own name and persona. The greeting is not repeated for later
turns; a later confirmed switch to the same agent creates a new activation and
greets again. Events are published through one FIFO queue so the handover event
always precedes the greeting in the live transcript, and stored history places
the handover divider before the destination's greeting row.

On the pipeline and on realtime models whose provider does not answer caller
turns itself, a caller utterance during the greeting is held: its final
transcript is deferred, the pipeline stream waits on the activation gate before
starting a caller turn, and the held turn is replayed once after playout
finishes. The pipeline greeting runs as a synthetic turn (instruction and
skipped caller-row persist), and those kickoff flags are cleared when playout
fails or is cancelled. Realtime providers with turn detection and automatic
response (`turn_detection` capability, including the OpenAI and Azure VAD
profiles and Gemini automatic activity detection) already answer caller speech
themselves, so their final caller transcripts during activation are recorded as
normal turns and no deferred reply is generated.

| From → to | Action |
| --- | --- |
| pipeline → pipeline | Swap the bridge and STT/TTS on the running agent, update VAD/endpointing, then run the awaited destination greeting. |
| realtime → realtime, same model and voice | Update instructions and tools in place, then run the awaited destination greeting. |
| realtime → realtime, different model or voice | Build a new realtime agent, wait for the activity handoff and commit, then run the awaited destination greeting. |
| pipeline → realtime | End the pipeline turn, install a realtime agent, wait for the handoff and commit, then run the awaited destination greeting. |
| realtime → pipeline | Build the bridge/STT/TTS, install a pipeline agent, commit, then run the awaited destination greeting. |

A cross-engine switch never runs inside the live tool or stream:
`AgentSession.update_agent` drains the current activity. The realtime delegate
tool returns `StopResponse` and schedules the switch; the pipeline schedules it
after its stream ends. The caller's row is stored once (the greeting turn skips
its own user persist), and recording, consent, the room, and the conversation
never restart. The switch retires only the old engine resources: bridge and
knowledge prefetcher, STT usage, realtime writer and usage recorder.

History dividers come from the turn that handed over: a pipeline turn keeps the
`handover` frame in its `ui_transcript` metadata, and a realtime turn writes
`metadata.voice_handover` on the manager's first assistant row (or first pipeline
assistant row for realtime-to-pipeline). Text chats with a voice agent run their
manager turn inside the same response and reuse the same identity and frame
contract.

## Pipeline latency

`stt_adapter.py` selects `elevenlabs.STT(model="scribe_v2_realtime")` for that
model, `openai.STT(use_realtime=True)` for the caller's own OpenAI key on
`gpt-4o-transcribe` or `gpt-4o-mini-transcribe`, and
`google.beta.GeminiSTT(model="gemini-3.5-transcribe-live")` for a Gemini
transcribe model (the catalog's batch `gemini-3.5-transcribe` name is mapped to
the Live variant), resolving each key through the shared credential path. All
three stream interim `transcript.interim` captions and keep VAD turn detection.
The Gemini stream disables the provider's own VAD and marks each caller VAD
segment as a Live activity, because the provider's silence timer otherwise
merges a caller's next prompt into the previous turn or drops it; each activity
finalizes about 0.3 s after the VAD end.
Every other model keeps `StreamAdapter(LiteLLMSTT)`, including `whisper-1`, the
diarize model, platform-keyed OpenAI, and an OpenAI credential whose API base is
not `api.openai.com`, since only that host is known to serve the realtime
transcription websocket. The language is the request's language when set and
detected otherwise, as on the batch path. Streaming STT seconds are metered from
`STTMetrics`; the batch path meters itself inside the LiteLLM STT provider, so
the two never double-count. A model with no credit service type (every OpenAI
and Gemini STT model today) records no usage on either path. `preemptiveGeneration` in the resolved settings enables
LiveKit's preemptive LLM and TTS generation for pipeline agents only; realtime ignores it.
While a consent answer is pending it stays off, and it turns back on once consent
resolves. End-of-turn waits depend on the STT mode (0.3 s VAD silence and
endpointing delay for streaming, 0.4 s for batch) and are overridable with the
`VOICE_VAD_MIN_SILENCE_SECONDS_*` and `VOICE_ENDPOINTING_MIN_DELAY_SECONDS_*`
variables.

For ElevenLabs, OpenAI and the Gemini 3.8 TTS models, `tts_adapter.py` streams
each finished sentence from the session's own `LiteLLMTTSProvider` and pushes
24 kHz mono 16-bit PCM frames as they arrive; there is no HTTP hop through
`APP_BASE_URL`. Gemini answers server-sent events whose `inlineData` parts are
base64 L16 PCM. Every other provider keeps the non-streaming LiteLLM call. A
stream that fails before its first frame falls back to that non-streaming call
for the same sentence; a failure after audio has started stops the sentence
without replaying it.

One provider serves the call until a manager handover replaces it. When the call
starts, `warm()` runs the credit
check and credential lookup in the background, and `VoiceChatBridge.start_warm_up`
loads the tools and builds the chat graph, so the first reply pays for neither.
The first turn waits for the graph warm-up only if it is still running. A sentence
never waits for billing: the usage post runs after the first audio chunk (or after
the whole sentence for non-streaming providers) and teardown drains the pending
posts. The credit check and credentials are cached for the call, so a credit
change or a vault rotation during a call takes effect on the next call.

Turn timing adds `endpointing_ms` (caller stopped to final transcript) and
`caller_to_speaking_ms` (caller stopped to first audio) beside the existing
`stt_ms`, `llm_first_token_ms`, `tts_first_audio_ms`, and `turn_total_ms`. The
pipeline also records the worker ladder on the caller's speech-end clock:

| Mark | Field | Meaning |
| --- | --- | --- |
| t1 | `t1_vad_end_ms` | VAD reports the caller stopped; always 0, the ladder's origin |
| t2 | `t2_eot_ms` | End-of-turn commit (final caller transcript) |
| t3 | `t3_stt_final_ms` | Final speech-to-text result |
| t4 | `t4_llm_start_ms` | Chat-engine stream starts |
| t5 | `t5_first_token_ms` | First assistant text delta |
| t6 | `t6_tts_start_ms` | First TTS call of the turn starts (stream request opens) |
| t7 | `t7_first_tts_frame_ms` | First decoded TTS frame (first streaming chunk) |
| t8 | `t8_first_publish_ms` | First frame pushed to the audio source |

Every turn also persists `turn_kind` (`caller` or `intro`) and `turn_index`
(caller turns only, so the AI-first introduction is index 0). The server cannot
observe the caller's acoustic speech end or the audible first frame, so the
gate is measured in the browser (`onTurnLatency` in `@avplatform/voice-client`,
`t9 - t0`) and by `benchmark.py`; the worker ladder only attributes the delay.
`caller_to_speaking_ms` (t8) is the first frame pushed to the room, before network
delivery and the browser's jitter buffer, so it under-reports the audible wait.
Realtime fills `endpointing_ms` and `caller_to_speaking_ms` from the provider's
speech-stop signal (LiveKit `user_state_changed`) and falls back to the finalized
caller transcript when no stop was reported; the provider's turn-detection
silence is not observable, so realtime first audio under-reports it. Its
provider `ttft_ms` and `duration_ms` stay alongside as provider data. The
p50/p95 benchmark built on these fields is in
`app/features/voice_sessions/README.md`.

Credential, credit, and BYOK-usage calls to WorkspaceAPIs and AccountsAPIs share
one keep-alive client (`app/core/http_clients.py`). A fresh TLS connection to the
local stack measured 370 ms median (491 ms p95) and blocked the audio loop on
every provider call; a pooled connection measured 2.3 ms median (3.5 ms p95).
`VaultCredentialManager` caches a successful secret for 300 s
(`VAULT_CACHE_TTL_SECONDS`, keyed by name, tenant, space, env and token) and never
caches a failure, so a rotation or revocation lands within one TTL. BYOK resolution
in `litellm_service` and realtime setup runs through `asyncio.to_thread` so the
vault HTTP call never blocks the event loop. The TTS credit preflight runs once
per provider instance (one voice call or one HTTP request); usage still posts for
every sentence. Batch STT (`StreamAdapter` over `LiteLLMSTT`) is provider-bound
after VAD end and measured 1.8-3.5 s locally; `scribe_v2_realtime`, the
OpenAI `gpt-4o` transcribe models on the caller's own key, and the Gemini
transcribe models are the low-latency options.

Knowledge-base retrieval normally sits between the final transcript and the first
LLM token. With streaming STT the interim transcript arrives while the caller is
still speaking, so `KnowledgePrefetcher.prefetch` starts the embedding call and
the vector query on it and restarts once the interim grows by a quarter, so the
query keeps up with the caller. The pipeline's `stream_turn` reuses the result
when the final transcript only adds a short suffix (up to 16 characters, over at
least 12 prefetched characters). Any other final is retrieved again, so a
rewritten transcript never answers from a different question. The realtime engine
uses the same prefetcher: an interim starts the retrieval, the `search_knowledge`
tool returns the matching result without a live query, and one caller turn allows
at most one live search. `retrieve_and_inject_kb_context` also caches
the context block per tenant, environment, KB selection and normalized query
(`KB_CONTEXT_CACHE_TTL_SECONDS`, `KB_CONTEXT_CACHE_MAX_ENTRIES`); repeated
questions skip both the embedding call and the vector query, and a KB edit stays
stale for at most the TTL. A failed lookup is not cached: the log warning names
the knowledge base and cause, the realtime tool returns an explicit lookup-failed
result with an error tool record, and pipeline voice and chat agent requests
inject a model-only failure note instead of silently omitting context. Flow Text AI
steps get no note and run without knowledge base context. A successful search
with no matching chunks still returns `No matching knowledge base content was
found.` with a successful tool record. The TTS first segment may also cut at a
clause boundary from 8 characters instead of 12, so audio starts on a short
lead-in.

## Running code

An agent with the Run Python action runs code (Commercial and Enterprise, sandbox on) only on a browser call by a
signed-in person (`voice_source` `Studio`), in that person's sandbox. Widget and phone calls run under the API key
creator's or an admin's identity, so they never do. A call runs code without asking, keeps none of the files or
variables, and removes its sandbox when it ends (unless another chat of the person has taken it over). Every run is in
the Code audit; `POST code-audit/entries` accepts the worker's credential for this.

## Escalation to a person

`__EscalationRules__Voice` reaches the worker already resolved and validated: an ordered
list of phone or SIP rules, each with an optional one-level fallback destination, plus the
global `reprompt` / `message` / `end` fallback. A legacy single-destination config is
synthesized into one phone rule by WorkspaceAPIs, so the worker has one shape to run.

The model gets one `transfer_to_human(reason, rule_id)` tool whose description carries the
rule labels and conditions. An unknown rule id logs and uses the first rule. The
coordinator speaks `WORKING_LINE`, then dials the primary destination. Phone and SIP share
one path: WorkspaceAPIs creates the Twilio call, and the media gateway in
`app/features/voice_telephony/` joins the accepted human to the caller's LiveKit room as
`human-agent`. A transfer is connected only when that participant arrives; the leg times
out after 45 s. A failed primary tries the fallback destination once, then the spoken
fallback runs. `aclose` cancels a leg that is still ringing when the call ends.

When the resolved settings enable `lastFallback`, a live call where the rule's primary and
fallback destinations all fail returns a `transfer_to_human` instruction to use the
configured Send Email tool to email the support address, then tell the caller the case was
created only after the email succeeds. The agent prompt carries the same guidance. If the
tool is unavailable or fails, the model uses the configured spoken fallback and does not
claim a case was created; for the `end` fallback it calls `end_call` before the goodbye so
the call still closes. Test mode still simulates the transfer and never emails.

The worker never sees the Twilio credential, caller ID, SIP domain, or From number; it
sends only the resolved E.164 number or `sip:` URI and optional DTMF. The transfer token
is scoped to one conversation and expires after one hour.

Test mode never calls Twilio. It speaks the working line, emits `escalation.simulated` with
the rule label, destination type, and fallback chain, waits one second, and runs the same
spoken fallback. Live calls emit `escalation.dialing`, `escalation.connected`, and
`escalation.failed` with `ruleId`, `destinationType`, `label`, and `fallback`; every
destination error uses the shared taxonomy (`telephony_not_configured`, `twilio_rejected`,
`sip_not_configured`, `sip_rejected`, `declined`, `timeout`). Answering-machine
detection is not wired, so there is no `voicemail` outcome.

Once connected, the worker switches to `PassiveAgent`: caller turns raise `StopResponse`,
the chat bridge suppresses replies, and the human owns the rest of the call. The caller's
audio and the human's audio flow through the gateway; the room recorder keeps capturing
the phone conversation throughout, and a human-leg transcriber saves both speakers'
utterances to the same conversation (caller and human speaker metadata, with the
`human_handoff` marker as the boundary) while the agent stays silent. A `human_handoff`
marker is persisted when the human takes over, and the UI shows "A person is handling this
call" until the human hangs up. When the human leaves or the handoff times out, the
transcriber flushes first and the agent resumes.

## Call recording and consent

`recording.py` starts an in-worker recorder only when the agent enables
`__CallRecording__Voice` and the consent service has issued a `ConsentGrant` for
`audio_recording`. The caller hears one short question before recording starts;
chat history is stored regardless of the answer, so recording is the only thing
asked about. The worker never announces the decision: a yes starts the recorder,
a no or timeout continues the call unrecorded, and both go straight into the
agent's opening when the agent speaks first. Silence, an unclear or low-confidence
answer, an off-topic reply, and any STT/LLM failure never grant; they are
re-asked within a small attempt and time budget and then treated as no.

Until that answer is applied, the utterance belongs to the gate alone: the
pipeline adapter opens no chat turn, the realtime transcript writer queues no item,
knowledge prefetch and preemptive generation are held, and realtime tool calls are
refused. Nothing said before the decision is replayed after it, and a decline or
timeout starts an unrecorded call rather than muting it.

Consent decisions are kept in memory for the call and published to the caller UI;
nothing about the decision is written to Azure. Recording startup runs behind the
caller's reply, so the opening is not delayed. WorkspaceAPIs still reads
any older `consent.json` sidecar to gate a recording download; a call without one
keeps the old allowed behaviour. A caller who
says "stop recording" stops the recorder first, deletes the partial audio, its
status sidecar, and the local file, and cannot re-grant in that call. When the
agent waives consent (`__CallRecordingConsentRequired__Voice` off), recording
starts after the agent session joins under `method=waiver` and the quality notice
plays before the opening. Audio-only OGG files go to the tenant's private blob
container at `recordings/{conversationId}.ogg`;
WorkspaceAPIs uses the same path for the owner's short-lived download link, and
the tenant-retention job deletes the file, its status sidecar, and any older
consent sidecar with the conversation.

The recorder is the LiveKit Agents SDK's in-process `RecorderIO` with a room-level
input channel (caller and human tracks mixed on the left) and the agent output on
the right, 48 kHz OGG/Opus. It runs on the worker's own encoder thread, so no
Egress container, Redis, or extra server is required; escalation never detaches
the recording, and a second human leg continues the same file and clock.
Recording needs `AZURE_BLOB_STORAGE_CONNECTION_STRING`; the worker uploads the
finalized file with bounded retries before the existing redaction pass runs.
Human-leg transcription uses the configured pipeline STT, or for a realtime
agent the provider's transcription model when derivable from its credential; when
none is available it logs once and skips the transcript, leaving the call and
recording untouched.
A recorder failure never fails the call, and a worker crash before the upload
loses that call's recording. Live speech and captions keep the actual values;
when voice redaction is on,
`recording_redaction.py` mutes the matching segments in the stored file after the
call ends and leaves it non-downloadable until that pass writes `redacted` or
`not_required`. The status sidecar also carries `startedAt`, the UTC time the
recorder began, which Studio uses to highlight the turn being played.

## Realtime providers

`realtime_adapters.py` is the only mapping from a resolved realtime setting to an
executable plugin. Realtime voice is BYOK only; the credential goes through the
same `resolve_credentials` path as the pipeline.

| Studio provider | Executed as | LiveKit plugin | Credential fields used |
| --- | --- | --- | --- |
| `openai` | `openai` | `openai.realtime.RealtimeModel` | `ApiKey`, optional `Url`/`Host` as base URL. |
| `azure` | `azure` | `openai.realtime.RealtimeModel.with_azure` | `ApiKey`, `Endpoint`, `ApiVersion`. The model is the Azure deployment name. |
| `googlegemini` (also `gemini`, `google`, `google_gemini`, `googleai`) | `gemini` | `google.beta.realtime.RealtimeModel` | `ApiKey`. |

Tenant model lists store LiteLLM model IDs (`openai/...`, `gemini/...`), so the
adapter strips the provider prefix before handing the model to the plugin.

The realtime voice comes from the same TTS voice setting the Studio realtime panel
shows (`ttsVoice.voice`). `ttsVoice.language` only filters that voice list in Studio:
the worker never sends it to a realtime, TTS, or STT provider, because the models
listen and answer in the language the caller speaks.
`ttsVoice.speed` applies to the OpenAI and Azure realtime models, which expose a
speed multiplier; Gemini Live uses the voice only.

Turn detection is provider-side and selected by
`VOICE_REALTIME_TURN_DETECTION`:

| Value | OpenAI | Azure | Gemini Live |
| --- | --- | --- | --- |
| `server_300` (default) | Server VAD: 300 ms silence, 300 ms prefix padding, threshold 0.5 | Plugin default | Automatic activity detection: 300 ms silence, 300 ms prefix padding, high start/end sensitivity |
| `semantic_high` | `semantic_vad`, `eagerness="high"` | Plugin default (the Azure beta protocol rejects the semantic option) | Same Gemini detection as `server_300` |
| `default` | Plugin default (`semantic_vad`, medium) | Plugin default (server VAD, 200 ms) | Plugin default |

An invalid value logs a warning and keeps `default`. Roll a profile back to
`default` if the A/B in `app/features/voice_sessions/README.md` shows false
end-of-turn or barge-in regressions, even when p95 improves.

An unknown or unwired provider is rejected before any provider client is
constructed. The allowlist mirrors `VoiceAgentGraphHelpers.AllowedRealtimeProviders`
in WorkspaceAPIs and `EXECUTABLE_REALTIME_PROVIDERS` in Studio, so publish and
runtime accept exactly the same providers.

## Realtime limits

- Live calls seed `ChatContext` from history capped by `memory.maxShortTermTurns`;
  test calls start without history. `memory.provider` is ignored and there is no
  ongoing summarization or windowed truncation; the realtime provider keeps its
  own conversation. Both modes persist finalized caller,
  assistant, and tool items and write the terminal conversation status on close.
- BYOK usage posts `RealtimeModelMetrics` at session end and periodically on long
  calls, and does not fail the call when posting fails.
- Realtime exposes only `approval == "auto"` tool actions as LiveKit function
  tools and runs them through the shared `ToolExecutor`, so credentials, Corsair,
  Outlook, and custom OpenAPI behaviour match chat. Human-approval actions are
  omitted because a call has no approval UI.
- Both engines offer `end_call` and `hold_call` (native function tools on
  realtime, bound auto-approved platform tools on the pipeline). When `end_call`
  succeeds, the session waits for the agent's goodbye to finish speaking (capped
  at 12 s), then closes the call with a normal close code. If the caller talks
  over the goodbye, the pending hang-up is cancelled. A successful `hold_call`
  mutes and pauses the call as described under [Call control](#call-control).
- With `knowledgeBase.names` set, `search_knowledge` is registered and the model
  is told to search once before a product answer. An interim transcript warms the
  same prefetcher the pipeline uses, so a matching search returns the warm result;
  a second live search in the same caller turn is refused. A lookup failure
  returns an explicit lookup-failed result and records the call as failed, while a
  successful search with no matching chunks records success. Memory summarization
  arrives in a later phase.
- With `skills` set, the configured skill instructions (including uploaded
  `SKILL.md` files) are resolved for the call's tenant, environment, and space
  and appended to the agent instructions before the call starts. Realtime has no
  per-message planner, so every configured skill stays available for the whole
  call.
- Pronunciation aliases are appended to the realtime instructions, including the
  scripted introduction, because a speech-to-speech model has no TTS text path
  to rewrite.
- `standard` noise cancellation runs in the worker for both engines
  (`noise_cancellation.py`); `telephony` is rejected at publish. See
  [Noise cancellation](../app/features/voice_sessions/README.md#noise-cancellation).
