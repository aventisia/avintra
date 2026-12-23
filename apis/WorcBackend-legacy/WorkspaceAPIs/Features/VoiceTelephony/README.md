# Voice telephony

Tenant-scoped Twilio Programmable Voice for the phone channel and for voice
escalation. Twilio dials the human leg for phone and SIP escalation; the media
gateway in llmpipeline joins that human to the caller's LiveKit room. There is
no LiveKit SIP service, Redis, or SIP/RTP port.

Phone numbers and the embedded widget are managed in Workspace under
**Telephony** (`/tenant/telephony`), never inside agent configuration.

## Tenant telephony setting

One Twilio account serves every VoiceAgent in the tenant. It is stored in
`run_TenantTelephonySettings` and edited by an admin (`TA`):

| Field | Meaning |
| --- | --- |
| `twilioCredentialName` | Update request field: the credential name, resolved across the tenant in the current environment or at tenant scope. |
| `twilioCredentialId` | Response only: the stored credential ID every webhook and call resolves. |
| `callerIdNumber` | Shared E.164 From for outbound calls without a mapped number, and the From for phone escalation. |
| `sipDomain` | Default Twilio SIP domain for SIP escalation rules. |
| `sipFromNumber` | E.164 number presented as From on SIP calls. |

The setting stores only the credential ID; the secret stays in the vault. Saving
trims the chosen credential name and resolves it across the tenant in the current
environment or at tenant scope, ignoring space filters, requires a `Twilio` type,
and reads the Account SID from the vault metadata plus
the decrypted Auth Token. The credential may be tenant-scoped or belong to a
space; phone webhooks resolve it by ID, so no space context is needed at call
time. It must use Auth Token authentication, because Twilio webhook signature
validation needs that token. The picker lists the current space's credentials
through `vault-credential/option-to-select?type=Twilio`.

Flow versions store none of these values. A missing setting fails at call time
with `telephony_not_configured` or `sip_not_configured`; publish validation checks
the configured formats. A SIP rule may name its own domain; otherwise the
tenant domain is used, and when the tenant has no SIP domain the rule must carry
one.

A Twilio trial account plays its own "Press any key to continue" announcement
before any TwiML from this API. It is not a `<Say>` or `<Gather>` this code
returns, and it stops only when the account is upgraded; no webhook or TwiML
change removes it.

`VOICE_TELEPHONY_PUBLIC_BASE_URL` is the public origin Twilio calls back to,
including the nginx API prefix, e.g. `https://avintra.example.com/workspace/api`.
Unset derives it from `APP_BASE_URL`. `VOICE_TELEPHONY_STREAM_URL` is the full
media-stream WebSocket URL Twilio connects to, e.g.
`wss://avintra.example.com/llmpipeline/api/v2/voice/telephony/stream`; unset
derives it from `APP_BASE_URL` through the standard nginx route.

## Phone numbers

`run_TelephonyPhoneNumbers` maps one tenant Twilio number to one routing mode:

- **Single agent** — `FlowId` set and no menu options. Inbound starts that flow
  immediately, with no prompt.
- **Menu** — `FlowId` null and 2–9 rows in `run_TelephonyMenuOptions`. Inbound
  speaks the number's optional `WelcomeMessage` first, then a one-digit DTMF
  menu, and starts the published flow the caller selects. A blank welcome
  message falls back to `Welcome.`.

`VoiceTelephonyController` exposes number CRUD and connect to `TA`; the list is
tenant-scoped by the global query filter, so an unknown ID returns 404 rather
than another tenant's row. Menu options are scoped to the number and tenant,
carry digits `1`–`9` unique per number, and store a flow ID rather than a
version.

- **Add** validates the routing payload before any Twilio call: exactly one of a
  flow ID or 2–9 menu options, unique digits, and every option flow published.
  It then verifies the number belongs to the tenant's Twilio account before it
  saves the mapping.
- **Update** uses the same validation and replaces options by digit, so a kept
  digit is updated instead of deleted and reinserted. A routing-only change does
  not reset `voiceUrlApplied`; changing the number does.
- **Connect** applies the inbound voice webhook to that Twilio number and marks
  `voiceUrlApplied`. It is explicit and never restores a previous webhook;
  deleting a mapping leaves Twilio's current webhook alone.
- **Delete** removes the mapping and cascades to its menu options.

An inbound call resolves the tenant and routing mode from the dialed number.
The owner of the anonymous conversation is the flow creator when that account
still exists, otherwise the number's creator; with neither the call fails with
409. The caller joins as `user-{ownerUserId}`. The caller-side gateway in
llmpipeline publishes the phone audio as that caller, so the agent, tools,
knowledge base, memory, and metering run exactly as for a browser call. The menu
phase runs before a session exists: it creates no conversation and consumes no
rate-limit quota. Options whose flow is unpublished or deleted are skipped in
the prompt and cannot be started by a stale digit.

Outbound calls require the `TA` role: `POST assist/voice/telephony/calls` with
`{ flowId, toNumber, variables? }`. The From number is the first tenant number
mapped to that flow, else the tenant `callerIdNumber`. With neither the request
fails with 422 `No phone number is connected to this agent. Set the telephony
caller ID.` The target number must be E.164, and premium-rate destinations are
refused before Twilio is called.

Limits are process-local, rolling one-hour counters per API instance
(`VoiceCallRateLimiter`): `VOICE_PHONE_CALLS_PER_TENANT_PER_HOUR` (default 60)
and `VOICE_PHONE_CALLS_PER_USER_PER_HOUR` (default 10). Inbound checks the
caller's number against the per-user limit, then the tenant limit. Outbound
checks the tenant limit, then the caller's user limit.

## Worker transfer

The worker posts `assist/voice/telephony/transfer` with its `voice-worker`
credential and the resolved destination only: an E.164 number or a full `sip:`
URI plus optional DTMF. WorkspaceAPIs re-checks that the credential is bound to
the conversation, rejects any destination that is not one of the agent's
resolved escalation rules, loads the conversation's flow version, resolves the
tenant telephony setting and Twilio account, creates the call, and returns
`{code, transferToken, transferId, callSid}`. `code` is `dialing` on success;
otherwise `destination_missing`, `dtmf_invalid`, `telephony_not_configured`,
`sip_not_configured`, `twilio_rejected`, or `sip_rejected`.
`assist/voice/telephony/transfer/cancel` fetches the leg, checks that its status
callback belongs to this conversation, and hangs it up.

`VOICE_WORKER_TOKEN_TTL_SECONDS` (default 7200) is the worker credential lifetime.

## Twilio webhooks

`TwilioVoiceWebhookController` is anonymous and validates the current Twilio
signature. Lookups are tenantless; the phone number resolves the tenant for
inbound, and the token carries the tenant for outbound and transfer. The auth
token cache is keyed by tenant and credential with a five-minute life, so a
rotated secret takes effect promptly.

- `POST inbound` (`to` form field) resolves the mapped number. A single-agent
  number starts the same session as a browser call with
  `VoiceSource = PhoneInbound` and returns `<Connect><Stream>` for the caller
  gateway. A menu number returns a `<Gather>` that speaks its welcome message
  and currently published options. An unmapped number, a bad signature, an unavailable agent,
  or a menu with no published options returns the same spoken TwiML and hangs
  up cleanly, so a prober cannot tell connected numbers apart.
- `POST inbound/menu?attempt=1|2` (`to`, `digits` form fields) validates the
  Twilio signature, matches the digit against the number's available options,
  and starts the selected session with the same caller-gateway TwiML. A wrong
  digit re-prompts once with `attempt=2`; a second wrong digit, a gather
  timeout, or a number that is no longer a menu speaks a goodbye and hangs up.
  The `attempt` query is part of the signed URL and only selects retry text.
- `POST answer/{outboundToken}` starts the published session with
  `VoiceSource = PhoneOutbound` when Twilio answers the outbound leg and returns
  the caller-gateway TwiML. An invalid token returns 401; a bad signature 403.
- `POST briefing/{transferToken}` speaks the summary and gathers one digit
  (1 accept, 2 decline, 15 s).
- `POST accept/{transferToken}` bridges an accepted human to the media gateway,
  or hangs up on decline.
- `POST status/{transferToken}` logs call lifecycle only.

The transfer token is HS512, scope `voice-telephony`, and expires after one hour.
The outbound token is scoped to the tenant, flow version, owner, and variables
and expires after ten minutes, which covers ringing without leaving a reusable
credential behind.

## Environment

| Variable | Used by | Purpose |
| --- | --- | --- |
| `VOICE_TELEPHONY_PUBLIC_BASE_URL` | WorkspaceAPIs | Public Twilio callback origin; defaults to `APP_BASE_URL`. |
| `VOICE_TELEPHONY_STREAM_URL` | WorkspaceAPIs | Media-stream WebSocket URL; defaults from `APP_BASE_URL`. |
| `VOICE_PHONE_CALLS_PER_TENANT_PER_HOUR` | WorkspaceAPIs | Inbound and outbound starts per tenant; default 60. |
| `VOICE_PHONE_CALLS_PER_USER_PER_HOUR` | WorkspaceAPIs | Inbound caller and outbound starts per user; default 10. |
| `VOICE_WORKER_TOKEN_TTL_SECONDS` | llmpipeline | Worker credential lifetime; default 7200. |

## Tenant runbook

1. Store the Twilio Account SID and Auth Token in a tenant vault credential.
2. As a tenant admin, open **Telephony** and select that credential, the caller ID,
   the SIP domain, and the SIP from number.
3. Add each Twilio number the tenant owns and map it to one published VoiceAgent
   or a menu of 2–9 published agents, then press **Connect** to apply the inbound
   webhook.
4. For a menu number, set its welcome message, call it, press each digit, and
   confirm the matching agent answers. Press a wrong digit once for the retry,
   then again for the goodbye; let the prompt time out once for the same clean
   hangup.
5. For SIP escalation, create a Twilio SIP Domain that reaches the tenant PBX,
   queue, or extension and note `<name>.sip.twilio.com`.
6. Place one test call to a single-agent number and one outbound call. For SIP,
   place a test escalation and confirm the PBX answers and DTMF reaches the
   queue.

## Testing

- `tests/bruno/WorkspaceAPIs/voice-telephony/` covers admin-only settings and
  numbers, tenant-scoped lookups, outbound authorization and validation, the
  spoken inbound failure, and menu routing validation (`17`–`24`). Worker-token
  transfer/cancel regression (`27`–`36`) guards `[AllowVoiceWorker]`: `27`/`31`
  need `VOICE_WORKER_TOKEN`, `VOICE_WORKER_CONVERSATION_ID`,
  `VOICE_WORKER_ROOM_NAME` (+ owner/room vars) and assert `data`/`message`
  (`dialing` vs `telephony_not_configured`/`destination_missing`), warning
  visibly when those variables are missing; `28`/`32` prove user tokens
  get 403 and `34`/`36` prove missing tokens get 401; `30`/`33`/`35` prove
  cross-conversation and wrong-room bindings get 403 (cancel binds the worker
  to the conversation only, so it has no wrong-room variant); set
  `VOICE_TRANSFER_EXPECT_DIALING=1` on a configured tenant to
  require `dialing`. Number ownership, a real menu call, and the call rate
  limits need a real test number; see the folder notes.
- `apis/llmpipeline/tests/test_voice_telephony_gateway.py` covers human and
  caller gateway tokens and forwarding.
- Escalation behaviour is verified by
  `apis/llmpipeline/tests/test_voice_escalation.py`; the publish-validation
  harness in `shared/ExecutorLibrary.Tests/VoiceAgent` covers the config rules.
