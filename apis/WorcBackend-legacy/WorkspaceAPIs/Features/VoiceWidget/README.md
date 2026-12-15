# Voice widget

Anonymous VoiceAgent sessions for one published agent on a customer website.
The widget is an embed script that opens a same-origin iframe; the iframe asks
WorkspaceAPIs for a LiveKit join token and runs the existing
`@avplatform/voice-client` call UI.

The key, agent, origins, and limits are managed on the Workspace **API keys**
page, and the install snippet is shown on **Telephony**. The widget never
appears inside agent configuration.

## Session endpoint

`POST assist/voice/widget/sessions` is anonymous and authenticated by an API key:

```
X-API-KEY: av-...
X-TENANT-ID: <tenant id>
X-Widget-Origin: https://shop.example.com
Content-Type: application/json

{ "variables": { "plan": "pro" } }
```

It is listed in `AppDefaultConfig:TenantIdInHeaderEndpoints`, so the anonymous
request resolves the tenant from `X-TENANT-ID`. The key lookup still runs under
that tenant's query filter: a key from another tenant is invalid.

Checks, in order:

1. The key has `widgetSession` and a `FlowId`.
2. The key belongs to the resolved tenant.
3. The embedding origin is in the key's `AllowedOrigins`.
4. `VOICE_WIDGET_SESSIONS_PER_KEY_PER_HOUR` (default 30) and
   `VOICE_WIDGET_SESSIONS_PER_TENANT_PER_HOUR` (default 120) allow the start.
   Both are process-local counters per API instance; a reservation is released
   when a later check or the session creation fails.
5. The agent has a published, non-archived version; the latest version wins, so a
   draft is never reachable.
6. Every supplied variable is declared by the agent; undeclared keys and values
   over 500 characters are refused, and the serialized set must stay under 4096
   characters (at most 20 variables).

The response is the standard `VoiceSessionDto` with a LiveKit room, server URL,
caller token, and conversation id. The anonymous conversation is owned by the
API key's creator and stores `VoiceSource = Widget`, so it counts against the
tenant session cap but not a user's cap.

The iframe's own `Origin` header names the Workspace host, so the embed script
sends the embedding page's origin in `X-Widget-Origin`. The backend normalizes
that header first and falls back to `Origin`/`Referer` for a same-origin page.

## End session endpoint

`POST assist/voice/widget/sessions/{conversationId}/end` is anonymous and uses
the same API key and origin checks as session creation, in order:

1. The key has `widgetSession` and a `FlowId`.
2. The key belongs to the resolved tenant.
3. The embedding origin is in the key's `AllowedOrigins`.
4. The agent has a version for the key's flow; otherwise 404.
5. An active widget conversation owned by the key's creator on one of those
   versions is completed with a blind `ExecuteUpdateAsync` write.

The write returns 200 `true` when one row completes and 404 when no active
row matches, so ending an already-ended or unknown session reports not found.
Repeating the call never reopens the session: the second call matches zero
active rows.

## API key scope

`run_ApiKeys.FlowId` and `AllowedOrigins` (JSONB) are only written when
`permissions.widgetSession` is true. A widget key must name one flow and at
least one bare http(s) origin. `ApiKeyAuthorize("widgetSession")` resolves the
key and stores the entity in `HttpContext.Items` for the controller.

Origins are normalized to a bare lowercase origin (no path, query, fragment, or
credentials) by both the frontend and `ApiKeyHelpers`.

## Widget assets

- `apps/workspace/public/voice-widget-embed.js` - shadow-DOM launcher and iframe,
  configured by `data-api-key`, `data-tenant-id`, `data-title`, `data-label`,
  `data-position` (`right` or `left`), and `data-variables` (JSON object). The
  iframe reports the embedding page's real origin, so it cannot be overridden.
- `apps/workspace/voice-widget.html` + `src/voice-widget/main.tsx` - the second
  Vite entry. Config travels in `location.hash`; the page reads it, starts the
  session, and posts `avintra-voice-widget:close` to the host on hang-up.
- `src/voice-widget/VoiceWidgetApp.tsx` - call UI built on
  `useLiveVoiceCall`/`@avplatform/voice-client`.

The embed script is served from the Workspace host. The iframe gets
`allow="microphone; autoplay"`.

## Hosting

`deploy/nginx/common_widget_headers.conf` sets the widget CSP:

- `frame-ancestors *` so any allowed customer site can frame the page;
- microphone for self only;
- `connect-src 'self' blob: wss:` for the media WebSocket, with no remote
  script, font, or style origin and `form-action 'none'`.

The snippet is included by both `deploy/nginx/sites-available/avintra.app.conf`
and `deploy/docker/nginx/frontend.conf`, and copied into both Docker build
stages by `deploy/docker/web.Dockerfile`. The media WebSocket route keeps long
proxy read/send timeouts for the duration of a call.

## Testing

- `tests/bruno/WorkspaceAPIs/voice-widget/` covers the allowed origin, a
  disallowed origin, a key without the permission, a revoked key, an unknown
  variable, an unpublished agent, and the per-key limit. Set
  `VOICE_WIDGET_FLOW_ID`, `WIDGET_ALLOWED_ORIGIN`, and OM credentials; the folder
  notes list the optional values.
- `apps/workspace/src/voice-widget/__tests__/widget-config.util.test.ts` covers
  hash config parsing.
- `apps/workspace/src/features/03-orchestrator/api-keys/utils/__tests__/` covers
  origin normalization and the widget scope form.
