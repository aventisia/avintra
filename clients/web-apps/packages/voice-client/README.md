# @avplatform/voice-client

Headless browser client for one voice call. It owns the LiveKit room, microphone,
remote audio, event parsing, and the call snapshot; it has no React and no app
auth. Apps supply the authenticated session bootstrap.

## Usage

```ts
import { VoiceSessionClient } from "@avplatform/voice-client";

const client = new VoiceSessionClient({
  createSession: (request, signal) => postSession(request, signal),
  endSession: (conversationId) => postSessionEnd(conversationId),
  onSnapshot: (snapshot) => render(snapshot),
});

await client.start({ flowVersionId, mode: "test" });
await client.toggleMute();
await client.resumeAudio();
await client.end();
await client.dispose();
```

`start` cancels the previous call's pending session request through the `signal`,
and `end` aborts it as well, so a session response that arrives after hang-up is
never joined. Teardown stops microphone capture before disconnecting (a stalled
signaling socket is bounded, then force-closed) and publishes the `ended`
snapshot first. `endSession` runs once for every created session on hang-up,
start timeout, failed join, or dispose, so the backend can free the active-session
slot even when no worker ever picks up the call. The host should keep that
request alive across unload (axios `fetchOptions: { keepalive: true }`): the
client ends an active call on `pagehide`, so closing the tab still ends the row.

`start` publishes `connecting` at once, runs `prepare`, then asks for the
microphone once before `createSession`, so a blocked, missing, or busy mic fails
with its own `microphone_*` error code and message and no session is created. It
then joins the room, enables the default microphone with the capture constraints
of the resolved `noiseCancellation` mode (echo cancellation is always on; `auto`
adds noise suppression and auto gain control; `standard` adds only gain control,
because the worker filters the audio), and piles up remote audio in
hidden `<audio>` elements. Snapshot `state` is one of `idle`, `connecting`,
`listening`, `thinking`, `speaking`, `ended`, `error`; `needsAudioResume` is set
when the browser blocks playback, and `isReconnecting` while LiveKit rejoins
after a network drop. `toolCallCueUrl` comes from the session response, null when
the agent's sound effects are off.

Mute works from `connecting` on: the client reconciles the microphone with the
wanted state after every publish, so the mic never stays live behind a muted
button, however quickly the caller clicks. A microphone that LiveKit mutes on its
own (device unplugged and no fallback) shows as muted with a `microphone_lost`
error. The microphone stays on while the worker reports `speaking`, so the caller
can interrupt the agent; echo cancellation keeps the agent from hearing its own
playback, and a manual mute always wins.

`measureLatency` (or `onTurnLatency`) runs the browser meter described in the
llmpipeline voice-sessions README; each sample also lands in the snapshot as
`lastHeardMs`. Detaching a track disconnects its Web Audio nodes.

## Worker events

`parseVoiceEvent` decodes the worker's `avintra.voice` data packets and ignores
unknown topics, malformed JSON, and unknown types. `applyVoiceEvent` is a pure
reducer over the call snapshot:

- `session.state` maps `processing` to `thinking` and `idle` to `listening`.
- `transcript.final` adds caller turns and agent turns keyed by `turnId`.
- `transcript.interim` keeps one caller caption that is replaced as the
  streaming STT revises it, then replaced by the final transcript. A partial
  left above an agent reply (the worker drops empty finals) is dropped by the
  next caller event, and every partial is dropped when the call ends.
- `tool.call` attaches to its agent turn, or creates a placeholder turn when the
  tool runs before the reply text.
- `skill.call` adds the active skill to its agent turn, or creates a placeholder
  turn when the worker reports it before the first reply.
- `transcript.final` without a `turnId` fills a blank agent placeholder turn, so
  realtime tool and skill calls stay on the reply they belong to.
- `timing` attaches display latency for the turn when it carries any measurement:
  the pipeline stages (`stt_ms`, `endpointing_ms`, `llm_first_token_ms`,
  `tts_first_audio_ms`, `caller_to_speaking_ms`) or the realtime
  `ttft_ms`/`duration_ms` pair.
- `error` keeps the call active until a close arrives; the message stays until
  the caller's next final transcript or the call ends.
- `session.closed` `1000` ends the call; any other code is an error that keeps
  the worker's last error message, or explains the code (`1011`, `4400`,
  `4403`) in plain language.

## Scripts

```sh
npm run test --workspace=@avplatform/voice-client
npx turbo run typecheck --filter=@avplatform/voice-client
npx turbo run lint --filter=@avplatform/voice-client
```

Tests cover the pure reducer and the wrapper's microphone, barge-in and lifecycle races
against a fake room; the real LiveKit wrapper is browser-only.
