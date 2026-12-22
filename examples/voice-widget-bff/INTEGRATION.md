# Voice widget BFF integration

This guide adds the two same-origin BFF endpoints the Avintra voice widget needs
on a customer website. The browser never receives the Avintra API key.

## 1. Create the widget API key

1. In Workspace, open **Telephony** and create an API key with the **Voice
   widget** permission.
2. Pick the published VoiceAgent, the allowed origins, and the session limits.
   The allowed origin must match the website origin where the widget is
   embedded.
3. Copy the key into the website server's secret store. It is shown only once.

## 2. Configure the server

Set these variables on the website server:

```sh
AVINTRA_WORKSPACE_API_URL=https://avintra.example.com/workspace/api
AVINTRA_TENANT_ID=your-tenant-id
AVINTRA_WIDGET_API_KEY=av-your-widget-key
AVINTRA_WIDGET_ORIGINS=https://shop.example.com
```

Use `AVINTRA_WIDGET_ORIGINS` for one key with several allowed origins separated
by commas, or `AVINTRA_WIDGET_ORIGIN` for a single-origin fallback. For several
agents, set `AVINTRA_WIDGET_AGENTS` to a JSON array of `basePath`, `apiKey`, and
`allowedOrigins` entries as shown in the [`README.md`](./README.md).

Set `AVINTRA_WIDGET_TRUST_PROXY=true` only when the server runs behind a
trusted reverse proxy.

## 3. Add the BFF routes

Either run the reference server:

```sh
node server.mjs
```

or copy its handler into the website's existing Node server:

```js
import { createVoiceWidgetBff } from "./voice-widget-bff/server.mjs";

const voiceWidgetHandler = createVoiceWidgetBff({
  authorize: async ({ req, action, origin, conversationId }) => {
    const session = await readYourSiteSession(req.headers.cookie);
    return Boolean(session) && (await checkYourBotProtection(req, action, conversationId));
  },
});

// Route requests for /api/avintra/voice/* to voiceWidgetHandler.
```

`authorize` is optional. Use it when the widget should require the website's own
login or bot protection. Return `true` to allow; any other value or thrown error
returns `403`.

The handler serves `/api/avintra/voice/sessions` and
`/api/avintra/voice/sessions/{conversationId}/end` in single-agent mode, or the
configured `basePath` for each entry in `AVINTRA_WIDGET_AGENTS`.

The BFF must stay same-origin: keep the `Origin`/`Referer` and `Sec-Fetch-Site`
checks, send the matched request origin as `X-Widget-Origin`, return no wildcard
CORS headers, and never log or return the API key.

## 4. Embed the widget

Add the snippet to the page and point `data-bff-url` at the BFF path:

```html
<script
  defer
  src="https://avintra.example.com/workspace/voice-widget-embed.js"
  data-bff-url="/api/avintra/voice"
  data-title="Voice assistant"
></script>
```

Adjust the host page CSP:

- allow the Avintra script origin in `script-src`;
- allow the Avintra widget origin in `frame-src`;
- allow `connect-src 'self'` for the BFF request;
- if a `Permissions-Policy` header is set, allow `microphone` for the Avintra
  widget origin.

Do not put secrets in `data-variables`; it is visible in page HTML.

## 5. Verify

1. Open the host page and click the widget launcher.
2. Start a call and confirm the BFF returns `200` for
   `POST /api/avintra/voice/sessions`.
3. Close the widget and confirm the BFF receives
   `POST /api/avintra/voice/sessions/{conversationId}/end`.
4. Confirm a request with a foreign `Origin` or without `Origin`/`Referer` is
   rejected and no API key appears in browser responses or server logs.

## 6. Migrate from `data-api-key`

1. Deploy the BFF and the new snippet without `data-api-key`.
2. Remove the old snippet attribute; the new embed script refuses to mount while
   `data-api-key` is present.
3. Rotate the old widget API key in Workspace, because the old snippet exposed
   it in page HTML.
