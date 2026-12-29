# Voice builder

The Studio VoiceAgent editor. The builder writes into the single Voice AI node;
the saved graph is the only source of runtime settings.

## Layout and gating

`VoiceBuilderForm` binds the node config form to the voice node and shows its
settings in tabs: Prompt, Engine, Context, Tools, Pronunciation, Handover,
Privacy, and Analysis (`VOICE_BUILDER_SECTION_META`). A tab that fails a required readiness
check carries a dot.

Publish (`PublishFlow`) and the test console (`VoiceTestConsole`) both read
`useVoicePendingChecks`. While the builder form is mounted it publishes its live
pending checks to `voice-builder.store`, because the form commits into the
canvas only at panel boundaries; otherwise, the hook computes the checks from
the voice node saved in the canvas store. The store resets when the form
unmounts.

`VoiceAgentStudio` shows the builder beside the test console. While a test
call is live, the console takes the whole view (`VoiceCallView`'s `stage`
variant: header, orb, call status, and controls on the left, the full-height
transcript on the right), and the split comes back when the call ends. The builder only
hides, so its state and the split size survive the call.

## Engine modes

| `__EngineMode__Voice` | Builder fields                                                                                                                                                            | Runtime                                                   |
| --------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------- |
| `pipeline` (default)  | Language model, TTS model and voice, STT model.                                                                                                                           | `voice_agent` pipeline through the LangGraph chat engine. |
| `realtime`            | Realtime model with provider, model, BYOK credential, plus language, voice, and speed. STT and TTS are hidden; pronunciation is sent to the model as spoken instructions. | `voice_agent` provider speech-to-speech plugin.           |

The engine choice uses the same two-card selector as Opening. Realtime provider,
model, and credentials come from `ModelConfigField`; language, voice, and speed
come from `__VoiceConfig__RealtimeVoice` for realtime and
`__VoiceConfig__PipelineVoice` for pipeline, so each engine keeps its own voice.
Saving empties the provider, model, and credential of the engine that is not
selected (`VOICE_ENGINE_MODEL_FIELDS`), so a saved node holds one engine's config
at a time. The builder mirrors the active engine's voice into
`__VoiceConfig__TextToSpeech`, which the runtime reads for both modes; agents
saved before this split seed both engines from that shared value on load. The
builder is the only writer of the per-engine copies: the generic node panel
still reads and writes the shared setting alone.
Both engines show the credential picker; only realtime asks for one, since
pipeline TTS runs on platform credentials when none is set. Once a provider,
model, and any required realtime credential are selected, Studio loads the
languages for that combination from the platform catalog. The voice picker
stays disabled until a language is selected; picking a language loads only the
voices offered for it. ElevenLabs and Gemini list languages or voices live for
the selected credential; OpenAI and Azure publish no list, so the server keeps
their tables per model and mode. Every provider needs a usable credential.
ElevenLabs voices match a language by their label or verified languages, and a
voice with neither is offered for every language. Gemini's speech voices are
offered for every language; its library and custom voices need a Gemini 3.8 TTS
model.
The "Voice language" field only helps pick a voice: the preview and the call never send it. Speed is
hidden for Gemini realtime, which ignores it. When no model is enabled for the
tenant, only the model field's "No … models are enabled" hint shows.
Realtime preview is hidden because the preview route synthesizes through a TTS
model, not a realtime model. New agents start with no language selected.

Realtime readiness requires a provider, a model, a credential name, and a voice.
The provider allowlist is mirrored in three places: `EXECUTABLE_REALTIME_PROVIDERS`
(`dynamic-config-panel/constants/model-providers.ts`), `AllowedRealtimeProviders`
(WorkspaceAPIs `VoiceAgentGraphHelpers`), and `realtime_adapters.py`. Change all
three together, or Studio will offer a provider that the worker rejects.

The test console reads the saved engine mode and model label through
`VoiceAgentStudio`; it does not infer the engine from a hard-coded default.

## Feedback in the builder

- A template applied on the Prompt tab is announced with an Undo action that
  puts back the goal, role, instructions, first speaker, introduction, and
  variables. The template adds an empty variable for each placeholder it uses,
  keeping any value already set. The toast no longer tells you to save, because
  a template is a draft edit like any other.
- A `{{placeholder}}` with no variable or an empty value blocks the Prompt check,
  so the test call and Publish stay disabled and name the placeholder to fill.
- A provider, model, credential, or language change behaves the same in
  Pipeline and Realtime and in the inline voice field. Changing the provider or
  credential clears the language and voice; changing the language clears the
  voice. Changing the model keeps saved values while the new catalog loads and
  clears only what the loaded catalog no longer offers. A saved language or
  voice the loaded catalog no longer offers is cleared with a visible "no longer
  offered" note instead of being replaced silently. A note under the voice
  pickers says what was cleared until a new voice is picked. A catalog failure
  keeps the saved selection untouched and shows an error with Retry.
- Starting a test call saves the draft only when something changed. The call view
  shows "Saving draft…" while that save runs, and a failed save shows its error
  without starting a call.
- Loading, credential, empty, and error states are distinct, and failures are
  never replaced with a saved fallback list: languages and voices each show a
  status while loading, a "no languages/voices offered" empty state, an error
  with its own Retry, and a credential prompt for realtime when no credential is
  selected. Settings that cannot be loaded and enabled models that cannot be
  loaded also say what failed and offer Retry. The Pronunciation tab says its
  settings could not be loaded, and a preview button that cannot play says why;
  that message clears once another voice is picked. Spinners expose an
  accessible name, "Loading voices…" is a status region, and a failed preview is
  announced to screen readers.
- Conversations opens even with no calls or a failed count; the view shows its
  own empty and error states.

## Personal data

The Privacy tab edits `__CallRecording__Voice`,
`__CallRecordingConsentRequired__Voice`, `__RedactionTranscriptEnabled__Voice`,
`__RedactionRecordingEnabled__Voice`, `__RedactionCategories__Voice`, and
`__ModelConfig__Redaction`. Call recording is off by default. When on, a second
switch controls whether the test console asks for consent before starting: with
consent required, the agent announces recording and a caller who leaves consent
unchecked gets an unrecorded call; without it, the agent records and announces
recording for quality purposes. Personal data redaction is a master switch over
two independent paths: saving transcripts and chat history, and muting the
stored recording. Turning the master on or off sets both paths, and turning call
recording on while redaction is on turns recording redaction on, so the order of
the two switches never leaves a recording unredacted. Each path can still be
turned off on its own. The configured AI model detects every configured
category; publishing is blocked when redaction is on with categories but no
model, so raw transcripts and recordings are never shipped. Transcript and
voice redaction are on by default with no categories; add the categories the
agent should protect. Categories are name-only; each row shows the
`[REDACTED:<name>]` label it writes, and an empty category list redacts nothing,
even when a model is configured. Agents saved before the split toggles keep
their old single switch and, when it was on with no categories, the legacy
five-category set. The batcher replaces detected values with
`[REDACTED:category]` in saved transcripts, chat history, and tool calls after
the row is written. Live captions keep the actual values. Recorded speech is
detected from text windows during the call and muted by timestamp after the call
ends; audio is never sent to the model. Voice redaction can only be changed
while call recording is on. The transcript webhook sends call metadata only and
never transcript content, so it needs no redaction pass.

The redaction mode and the recording replacement are no longer configurable:
every agent masks detected values and silences the matching recording audio.
Values saved earlier for either setting are ignored and fall back to those
defaults.

## Transcript webhook

The Privacy tab's Transcript webhook stage edits
`__TranscriptWebhookEnabled__Voice`, `__TranscriptWebhookUrl__Voice`, and
`__TranscriptWebhookSecret__Voice`. When enabled it asks for an HTTPS endpoint
and an optional plain-text "Signing secret(optional, min 16 chars)" input
(placeholder "At least 16 characters", with a Show signing secret toggle); no
Vault credential picker is used. The helper copy explains that when the secret
is set each delivery is HMAC-SHA256 signed and the receiver verifies the
`X-Avintra-Signature` header (`t=…,v1=…`) by recomputing the digest over
`${timestamp}.${rawBody}` with that secret. Publishing blocks an enabled webhook
without a valid HTTPS URL (userinfo is rejected), rejects a set signing secret
shorter than 16 characters in either toggle state (the secret is preserved
exactly, including whitespace), and rejects a legacy credential-reference
object until its secret is re-entered as plain text, which the tab says next to
the input. A stored secret keeps the input visible while the webhook is off, so
an invalid one can be fixed. Exported agent JSON never contains the secret.

Delivery sends one best-effort `transcript.ready` notification after each call
ends, including Studio test calls, so test calls can verify the endpoint without
publishing. Temporary failures are retried. The event body carries metadata only, never transcript
content: `event`, `phase`, `final`, `conversation_id`, `room_name`, `call_type`,
`agent` identity (`id`, `name`, `versionId`), top-level `mode` (`test` for test
calls, `live` for live calls), `created_at`, and `ended_at`. Every request also
carries `X-Avintra-Event: transcript.ready`, a unique `X-Avintra-Delivery-Id`, and one
stable `X-Avintra-Idempotency-Key: voice-transcript-<conversationId>` per
conversation. When a signing secret is set, requests carry
`X-Avintra-Signature: t=<timestamp>,v1=<hex>` where the digest is HMAC-SHA256 over
`<timestamp>.<raw body>`; without a secret the delivery is sent unsigned.
Redirects and private targets are blocked, failures are logged and ignored, and
delivery never interrupts call teardown. The Privacy stage mark and old Features
card badge require a valid URL and secret to show configured.

## Call analysis

The Analysis tab edits `__AnalysisEnabled__Voice` (off by default),
`__ModelConfig__Analysis`, `__AnalysisResults__Voice` (ticked standard results),
`__AnalysisCriteria__Voice` (`{ id, statement }`), and `__AnalysisFields__Voice`
(`{ id, name, type, description, options }`, type `text`, `number`, `boolean`, or
`list`). After a test or live call the voice worker reads the saved transcript with
that model and stores what it found with the call; Conversations shows it. While
analysis is on, the tab blocks Publish and test calls until it has a model, at least
one result, criterion, or field, and no incomplete one. Limits live in
`VOICE_ANALYSIS_LIMITS` and mirror `VoiceAgentAnalysisHelpers` in WorkspaceAPIs,
which also rejects a model the tenant has not enabled.

## Handover

The Handover tab has two stages: Agent2Agent handover and Escalation to a person.
Agent2Agent handover is the UI name for what the saved keys, the API, and the
voice worker call manager agents; those names stay because saved flows use them.

Agent2Agent handover edits `__ManagerAgents__Voice`, a list of up to 10 Voice
agent flows, with the same attach list the Context tab uses (`ResourceList`). It
reads the current space's published agents and accessible unpublished Voice agents
from the agent `published` API once per space and keeps the unarchived Voice
agents other than the current flow. Unpublished agents are marked in the list and
warned about when publishing. On save the first id is mirrored into `__ManagerAgent__Voice`
for older readers, and an older flow that only has that legacy key appears as a
one-item list. The list is optional, so it adds no readiness check.

Every selected manager is a peer: any agent in the list can hand over to any
other agent or back to the primary. Depth is assigned by the backend when the
registry loads, with the primary at 0 and managers at 1–10. A manager answers with
its own published engine, provider, model, credential, voice, persona, tools,
knowledge base, skills, memory, variables, and pronunciations; a manager saved
before engine switching exists keeps the primary's engine. Both the live call and
history label every assistant turn with the active agent's name and draw a
divider at the handover.

In Escalation to a person, the agent picks the rule whose condition matches the
call, or the first rule when it names none, and dials only that rule's destination
and its fallback. Its Last fallback switch stores
`__EscalationLastFallbackEnabled__Voice` and `__EscalationLastFallbackEmail__Voice`.
When enabled on a live call, a support team email is required and must be a single valid
address. After the selected rule's primary and fallback destinations all fail, the
agent uses the Send Email tool selected on the Tools tab to email that address and
creates a support case, then tells the caller the case was created successfully.
If the email tool is missing or fails, the existing spoken fallback runs and the
agent never claims a case was created; an End spoken fallback still calls `end_call` to
close the call. Test calls simulate the transfer and do not send email. Existing spoken
fallback settings remain unchanged.

## Shared settings

`__PreemptiveGeneration__Voice` is the Engine tab's "Preemptive generation"
switch, shown only in pipeline mode. It is the same
setting the generic node panel lists under Voice Sessions. Only pipeline
sessions apply it; realtime sessions use the provider's turn detection and
ignore the saved value. A node saved before the switch existed shows it on but
runs with it off until its next save stores the on default. The Noise
cancellation card applies to both engines:

- `auto` maps to browser noise suppression, echo cancellation, and auto gain
  control in `@avplatform/voice-client`.
- `none` keeps echo cancellation on and turns browser noise suppression and auto
  gain control off.
- `standard` keeps only the caller's voice on the server. Phone calls, and calls past the
  server's limit, run unfiltered; the test call shows live whether audio is being filtered.
- `telephony` is rejected at publish and not offered in the builder.

A live call starts only from the latest published version of an agent. Once a
newer version is published, the settings request for an older published version
is refused with "A newer version of this voice agent is published", so a stale
link or an open session cannot start a call on superseded settings.

The builder's readiness checks live in `utils/voice-builder.util.ts`; publish
validation in WorkspaceAPIs is authoritative and runs again on the server.
