# Voice widget

Anonymous VoiceAgent sessions for one published agent on a customer website.
The widget is an embed script that opens a same-origin iframe. The iframe asks
the embed script on the host page for sessions over `postMessage`; the embed
script calls the host website's same-origin BFF, and the BFF asks WorkspaceAPIs
for a LiveKit join token with a server-side API key. The iframe then runs the
existing `@avplatform/voice-client` call UI.

The API key, tenant, agent, origins, and limits stay on the customer's server.
The browser never receives the API key. The key, agent, origins, and limits are
managed on the Workspace **API keys** page, and the install snippet is shown on
**Telephony**. The widget never appears inside agent configuration.

## Host BFF

The host website implements two same-origin endpoints under a base path, for
example `/api/avintra/voice`:

```
POST {bffBase}/sessions
Content-Type: application/json

{ "variables": { "plan": "pro" } }

200 { "data": VoiceSessionDto }
4xx/5xx { "message": "..." }

POST {bffBase}/sessions/{conversationId}/end

200 { "data": true }
```

The BFF reads these values from its server-side environment:

- `AVINTRA_WORKSPACE_API_URL` - Workspace API base, e.g.
  `https://avintra.example.com/workspace/api`.
- `AVINTRA_TENANT_ID` - tenant that owns the widget keys.
- `AVINTRA_WIDGET_API_KEY` - the widget-scoped key. Never send it to the browser.
- `AVINTRA_WIDGET_ORIGINS` - comma-separated allowed origins for that key;
  `AVINTRA_WIDGET_ORIGIN` remains a single-origin fallback.
- `AVINTRA_WIDGET_AGENTS` - JSON array of `{ basePath, apiKey, allowedOrigins }`
  entries for multiple agents on separate same-origin URLs.
- `AVINTRA_WIDGET_RATE_LIMIT_MAX` and
  `AVINTRA_WIDGET_RATE_LIMIT_WINDOW_MS` - reference BFF per-client rate limit
  (defaults 30 requests per 60 seconds).
- `AVINTRA_WIDGET_TRUST_PROXY` - reference BFF reads the client IP from
  `X-Real-IP`/`X-Forwarded-For` and protocol from `X-Forwarded-Proto` only when
  enabled behind a trusted proxy.

Each widget key is scoped to one agent but may allow several origins. Create
one key per agent and expose each agent under its own BFF base path; the embed
snippet's `data-bff-url` chooses that path. The BFF validates the request
origin against the selected agent's allowlist and forwards the matched origin
as `X-Widget-Origin`.

For each call the BFF sends the existing server-to-server headers:

```
X-API-KEY: <AVINTRA_WIDGET_API_KEY>
X-TENANT-ID: <AVINTRA_TENANT_ID>
X-Widget-Origin: <origin matched by the agent's allowlist>
Content-Type: application/json
```

The BFF must:

- accept only same-origin requests (`Origin`/`Referer` and `Sec-Fetch-Site`);
- return no wildcard CORS headers and `Cache-Control: no-store`;
- send `X-Content-Type-Options: nosniff` and a restrictive CSP on JSON responses;
- validate `variables` size/shape before forwarding;
- never return or log the API key or upstream request headers;
- map upstream 401/403/5xx failures to a generic client error;
- rate-limit per visitor and require the host site's own session or bot
  protection when the widget should not be anonymous.

`Origin`/`Referer` checks stop cross-site browser abuse, but non-browser clients
can spoof those headers, so the rate limit and host auth/bot check matter for
anonymous widgets. `data-variables` is visible in page HTML and must not carry
secrets or sensitive customer data. The reference BFF exposes an `authorize`
callback for the host site's own session or bot check.

A minimal Node reference implementation lives in
[`examples/voice-widget-bff`](../../../../../examples/voice-widget-bff/README.md),
with customer setup steps in
[`INTEGRATION.md`](../../../../../examples/voice-widget-bff/INTEGRATION.md). The
product setup guide is `clients/docs/content/workspace/voice-widget.mdx`.

The install snippet has no key or tenant:

```html
<script
  defer
  src="https://avintra.example.com/workspace/voice-widget-embed.js"
  data-bff-url="/api/avintra/voice"
  data-title="Voice assistant"
></script>
```

`data-bff-url` is required and must resolve to the same origin as the host
page. `data-api-key` is rejected; old snippets must be migrated and their keys
rotated. `data-tenant-id` is no longer read.

## Session endpoint

`POST assist/voice/widget/sessions` is anonymous and authenticated by the API
key supplied by the host BFF:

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

The iframe's own `Origin` header names the Workspace host, so the BFF sends the
host page's origin in `X-Widget-Origin`. The backend normalizes that header
first and falls back to `Origin`/`Referer` for a same-origin page.

## End session endpoint

`POST assist/voice/widget/sessions/{conversationId}/end` is anonymous and uses
the same API key and origin checks as session creation. It is also listed in
`AppDefaultConfig:TenantIdInHeaderEndpoints` (as
`post:/assist/voice/widget/sessions/end`, since the resolver strips the GUID),
so anonymous end requests resolve the tenant from `X-TENANT-ID`. Checks, in
order:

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

- `apps/workspace/public/voice-widget-embed.js` - shadow-DOM launcher, iframe,
  and host-page BFF bridge. Configured by `data-bff-url`, `data-title`,
  `data-label`, `data-position` (`right` or `left`), and `data-variables` (JSON
  object). The iframe reports the embedding page's real origin, so it cannot be
  overridden. The iframe is not loaded on page load: it loads on click, or is
  preloaded on hover/focus/touch intent (intent preloading is skipped for
  `saveData`), and is removed on close to release microphone capture.
- `apps/workspace/voice-widget.html` + `src/voice-widget/main.tsx` - the second
  Vite entry. Config travels in `location.hash` as only `origin` and `title`;
  the page reads it, requests sessions from its parent over `postMessage`, and
  posts `avintra-voice-widget:close` to the host on hang-up.
- `src/voice-widget/widget-host-bridge.util.ts` - iframe side of the
  `postMessage` bridge. It never calls WorkspaceAPIs directly.
- `src/voice-widget/VoiceWidgetApp.tsx` - call UI built on
  `useLiveVoiceCall`/`@avplatform/voice-client`.

The embed script is served from the Workspace host. The iframe gets
`allow="microphone; autoplay"`. The iframe no longer calls the Workspace API;
the host page's embed script calls its own origin's BFF, so the host page CSP
needs `connect-src 'self'`.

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
  the hash config and rejects legacy key-bearing hashes.
- `apps/workspace/src/voice-widget/__tests__/widget-host-bridge.util.test.ts`
  covers the iframe-to-parent bridge.
- `examples/voice-widget-bff/server.test.mjs` covers the reference BFF's
  credentials, multi-origin/multi-agent routing, same-origin check, rate limit,
  authorize hook, validation, and error mapping.
- `apps/workspace/src/features/03-orchestrator/api-keys/utils/__tests__/` covers
  origin normalization and the widget scope form.
