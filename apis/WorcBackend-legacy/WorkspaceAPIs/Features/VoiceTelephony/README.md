# Voice telephony

Twilio Programmable Voice used by voice escalation. Twilio dials the human leg for both
destination types; the media gateway in llmpipeline joins that human to the caller's
LiveKit room. There is no LiveKit SIP service, Redis, or SIP/RTP port.

## Agent telephony settings

Escalation telephony is part of the agent's Voice AI node configuration, not a tenant
entity:

| Key | Meaning |
| --- | --- |
| `__CredentialName__Twilio` | Vault credential holding the Twilio Account SID and Auth Token. |
| `__TelephonyCallerId__Voice` | E.164 number presented on phone escalation. |
| `__TelephonySipDomain__Voice` | Default Twilio SIP domain for SIP escalation. |
| `__TelephonySipFromNumber__Voice` | E.164 number presented as From on SIP calls. |

The Twilio secret stays in the vault under the credential name; the SIP credentials stay
in the tenant's Twilio SIP Domain or trunk. Publish validation only checks the formats of
these values, because a missing value surfaces at dial time as `telephony_not_configured`
or `sip_not_configured`. A SIP rule can name its own domain; otherwise the agent domain is
used, and validation rejects a SIP rule when neither supplies one.

`VOICE_TELEPHONY_PUBLIC_BASE_URL` is the public origin Twilio calls back to, including the
nginx API prefix, e.g. `https://avintra.example.com/workspace/api`. Unset derives it from
`APP_BASE_URL`. `VOICE_TELEPHONY_STREAM_URL` is the full media-stream WebSocket URL Twilio
connects to, e.g. `wss://avintra.example.com/llmpipeline/api/v2/voice/telephony/stream`;
unset derives it from `APP_BASE_URL` through the standard nginx route.

## Worker transfer

The worker posts `assist/voice/telephony/transfer` with its `voice-worker` credential and
the resolved destination only: an E.164 number or a full `sip:` URI plus optional DTMF.
WorkspaceAPIs re-checks that the credential is bound to the conversation, rejects any
destination that is not one of the agent's resolved escalation rules, loads the
conversation's flow version to read the agent's telephony values, resolves the Twilio
account from the caller's space or a tenant-wide credential, creates the call, and returns
`{code, transferToken, callSid}`. `code` is `dialing` on success; otherwise
`destination_missing`, `dtmf_invalid`, `telephony_not_configured`, `sip_not_configured`,
`twilio_rejected`, or `sip_rejected`.
`assist/voice/telephony/transfer/cancel` fetches the leg, checks that its status callback
belongs to this conversation, and hangs it up.

`VOICE_WORKER_TOKEN_TTL_SECONDS` (default 7200) is the worker credential lifetime.

## Twilio webhooks

`TwilioVoiceWebhookController` is anonymous and validates the current Twilio signature.
The transfer token carries the credential name so the webhook can load the same Twilio
auth token without a tenant setting; the token cache is keyed by tenant and credential
with a five-minute life, so a rotated secret takes effect promptly.

- `POST briefing/{transferToken}` speaks the summary and gathers one digit (1 accept, 2
  decline, 15 s).
- `POST accept/{transferToken}` bridges an accepted human to the media gateway at
  `wss://{APP_BASE_URL}/llmpipeline/api/v2/voice/telephony/stream`, or hangs up on decline.
- `POST status/{transferToken}` logs call lifecycle only.

The transfer token is HS512, scope `voice-telephony`, and expires after one hour.

## Tenant runbook

1. In Twilio Console, confirm the number used for phone escalation and as the SIP From
   number.
2. For SIP destinations, create a Twilio SIP Domain (or Elastic SIP trunk) that reaches the
   tenant PBX, queue, or extension; note `<name>.sip.twilio.com`.
3. Store the Twilio Account SID and Auth Token in a vault credential, then pick that
   credential and fill the caller ID, SIP domain, and SIP from number in the agent's
   Handover tab.
4. Place one test call to the SIP target and confirm the PBX answers and DTMF reaches the
   queue. If the PBX only answers a DID, use a `did` target plus DTMF.

Escalation is verified by `apis/llmpipeline/tests/test_voice_escalation.py`; the
WorkspaceAPIs transfer and webhook paths are covered by the publish-validation harness in
`shared/ExecutorLibrary.Tests/VoiceAgent`.
