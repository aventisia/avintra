# Voice sessions

`VoiceSessionsController` bootstraps authenticated voice calls and exposes
history/recording endpoints. `VoiceSessionService` creates the Voice
conversation row, resolves settings through `VoiceAgentSettingsResolver`, and
calls llmpipeline; channel sessions (Studio test, widget, phone) share the same
conversation path.

## Transcript webhook

The VoiceAgent node stores `__TranscriptWebhookEnabled__Voice`,
`__TranscriptWebhookUrl__Voice`, and the optional plain-text
`__TranscriptWebhookSecret__Voice` (at least 16 characters when set; HMAC-SHA256
signing key). Publish validation requires an absolute HTTPS URL without userinfo
when enabled and enforces the 16-character minimum when a signing secret is set
(in either toggle state, preserving whitespace exactly). A legacy
credential-reference object is rejected with a re-enter-as-plain-text message.
Delivery is sent unsigned when no signing secret is configured.

Delivery is one best-effort `transcript.ready` notification POST at session end;
there is no delivery table, column, retry schedule, or diagnostics endpoint. The
notification carries call metadata only, never transcript content. After the
worker flushes the transcript and redaction, it sends a worker-authenticated
`POST /assist/voice/conversations/{conversationId}/transcript-webhook` (5 s
timeout, errors swallowed so teardown is never interrupted; the trigger runs at
most once per session and the outer teardown `finally` covers a timed-out
`_finish`). The controller accepts only the `VoiceWorker` scheme whose signed
`conversation_id` claim matches the path; a user token gets 403.
`VoiceTranscriptWebhookDispatcher` then:

- loads the tenant/user-owned voice conversation and its flow version with
  explicit `IgnoreQueryFilters` tenant checks;
- reads the recorded call mode from the internal voice-history carrier
  (`VoiceHistoryMetadata.ReadMode`, defaulting to `live`) and derives the
  environment (`test` → Dev, `live` → Prod);
- reads the flow's optional plain-text signing secret exactly as stored, without
  looking up Vault credentials; a legacy non-string secret skips delivery with a
  warning instead of downgrading to unsigned;
- mints an owner machine JWT and posts once to llmpipeline's
  `/api/chat/conversations/{conversationId}/transcript-webhook` route with
  `X-Env-Type` and flow `X-Space-Id` headers and the optional secret, agent
  identity, mode, ended-at timestamp, and stable idempotency key.

llmpipeline loads only the owned conversation row to compose the event metadata
(`event`, `phase`, `final`, `conversation_id`, derived `room_name`, normalized
`call_type`, `agent`, `mode`, `created_at`, `ended_at`) and sends it once. It
adds `X-Lyzr-Event: transcript.ready`, a unique `X-Lyzr-Delivery-Id`, and the
stable `X-Avintra-Idempotency-Key: voice-transcript-<conversationId>` header.
When a signing secret is set, it sends
`X-Lyzr-Signature: t=<timestamp>,v1=<hex>` where `<hex>` is
HMAC-SHA256 over `<timestamp>.<raw body>`. Without a secret the delivery is
sent unsigned. Failures, including blocked targets, timeouts, and receiver
errors, are logged with the target host and safe error code only and ignored.
The signing secret, full URL, request body, headers, and transcript are never
logged; transcript content is never loaded or sent.
