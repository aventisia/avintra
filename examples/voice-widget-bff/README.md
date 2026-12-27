# Voice widget reference BFF

Minimal Node BFF for the Avintra voice widget. It holds the widget API key on
the server and exposes two same-origin endpoints for the host page's embed
script:

- `POST /api/avintra/voice/sessions`
- `POST /api/avintra/voice/sessions/{conversationId}/end`

It uses only the Node standard library and runs on Node 18 or newer. See
[`INTEGRATION.md`](./INTEGRATION.md) for customer setup and the product guide
at [`clients/docs/content/workspace/admin/voice-widget.mdx`](../../clients/docs/content/workspace/admin/voice-widget.mdx) (published at https://docs.aventisia.com/workspace/admin/voice-widget).

## Environment

| Variable | Required | Value |
| --- | --- | --- |
| `AVINTRA_WORKSPACE_API_URL` | yes | Workspace API base, for example `https://avintra.example.com/workspace/api` |
| `AVINTRA_TENANT_ID` | yes | Tenant that owns the widget key |
| `AVINTRA_WIDGET_API_KEY` | single-agent | Widget-scoped API key |
| `AVINTRA_WIDGET_ORIGINS` | single-agent | Comma-separated origins allowed for that key |
| `AVINTRA_WIDGET_ORIGIN` | single-agent fallback | One origin when `AVINTRA_WIDGET_ORIGINS` is unset |
| `AVINTRA_WIDGET_AGENTS` | multi-agent | JSON array of `{ "basePath", "apiKey", "allowedOrigins" }` entries |
| `AVINTRA_WIDGET_RATE_LIMIT_MAX` | no | Requests per client per window, default `30` |
| `AVINTRA_WIDGET_RATE_LIMIT_WINDOW_MS` | no | Rate-limit window in milliseconds, default `60000` |
| `AVINTRA_WIDGET_TRUST_PROXY` | no | `true`, `1`, or `yes` to honor `X-Real-IP`, `X-Forwarded-For`, and `X-Forwarded-Proto` behind a trusted proxy |
| `PORT` | no | Standalone server port, default `3000` |

The single-agent mode mounts `/api/avintra/voice`; set the embed snippet's
`data-bff-url` to that path. For multiple agents, set `AVINTRA_WIDGET_AGENTS`
to expose each agent under its own `basePath` and point each page's
`data-bff-url` at the matching path:

```json
[
  {
    "basePath": "/api/avintra/voice/sales",
    "apiKey": "av-sales-widget-key",
    "allowedOrigins": ["https://shop.example.com"]
  },
  {
    "basePath": "/api/avintra/voice/support",
    "apiKey": "av-support-widget-key",
    "allowedOrigins": ["https://help.example.com"]
  }
]
```

## Authorize hook

`createVoiceWidgetBff` accepts an optional `authorize` callback for the host
site's own session or bot check. Return `true` to allow the request; any other
value or a thrown error rejects it with `403`.

```js
import { createVoiceWidgetBff } from "./server.mjs";

const handler = createVoiceWidgetBff({
  authorize: async ({ req, action, agent, origin, conversationId }) => {
    const user = await readHostSession(req.headers.cookie);
    return Boolean(user) && (await checkBot(req, action));
  },
});
```

## Behavior

- Accepts only same-origin requests: checks `Origin`/`Referer` against the
  request's own origin and requires `Sec-Fetch-Site: same-origin` when present.
- Validates the request origin against the selected agent's allowlist and sends
  the matched origin as `X-Widget-Origin`.
- Sends `X-API-KEY` and `X-TENANT-ID` only from server-side config. It never
  returns or logs the API key or upstream request headers.
- Validates variables shape and size before forwarding: object of string values,
  at most 20 entries, each value at most 500 characters, serialized JSON at most
  4096 characters, and request body at most 8 KB.
- Adds `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, and a
  restrictive CSP to JSON responses. It returns no CORS headers.
- Maps upstream `401`, `403`, `5xx`, network errors, and malformed upstream
  responses to `502` with a generic message. Safe `4xx` messages pass through.
- Applies an in-memory per-client rate limit. This is process-local; use a shared
  store when running more than one instance.

## Run and test

```sh
AVINTRA_WORKSPACE_API_URL=https://avintra.example.com/workspace/api \
AVINTRA_TENANT_ID=your-tenant-id \
AVINTRA_WIDGET_API_KEY=av-your-widget-key \
AVINTRA_WIDGET_ORIGINS=https://shop.example.com \
node server.mjs
```

```sh
node --test server.test.mjs
```
