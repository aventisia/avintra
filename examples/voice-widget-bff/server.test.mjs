import assert from "node:assert/strict";
import { createServer } from "node:http";
import test from "node:test";

import { createVoiceWidgetBff } from "./server.mjs";

const WORKSPACE_URL = "https://workspace.example.com/workspace/api";
const BASE_ENV = {
  AVINTRA_WORKSPACE_API_URL: WORKSPACE_URL,
  AVINTRA_TENANT_ID: "tenant-1",
  AVINTRA_WIDGET_API_KEY: "av-widget-secret",
};

const jsonResponse = (payload, status = 200) => ({
  ok: status >= 200 && status < 300,
  status,
  json: async () => payload,
});

const startBff = async ({ env = {}, fetchImpl, authorize, now } = {}) => {
  let handler;
  const server = createServer((req, res) => {
    if (!handler) {
      res.writeHead(500);
      res.end();
      return;
    }
    void handler(req, res);
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const { port } = server.address();
  const origin = `http://127.0.0.1:${port}`;
  const upstreamCalls = [];
  const defaultFetch = async (url) =>
    String(url).endsWith("/end")
      ? jsonResponse({ data: true })
      : jsonResponse({
          data: {
            conversationId: "conv-1",
            serverUrl: "wss://room.example.com",
            clientToken: "caller-token",
          },
        });
  const wrappedFetch = async (url, init) => {
    upstreamCalls.push({ url: String(url), init });
    return fetchImpl ? fetchImpl(url, init) : defaultFetch(url);
  };
  const originEnv = typeof env === "function" ? env(origin) : env;
  handler = createVoiceWidgetBff({
    env: {
      ...BASE_ENV,
      AVINTRA_WIDGET_ORIGINS: origin,
      ...originEnv,
    },
    fetchImpl: wrappedFetch,
    authorize,
    now,
  });
  return {
    origin,
    upstreamCalls,
    async close() {
      await new Promise((resolve, reject) =>
        server.close((error) => (error ? reject(error) : resolve())),
      );
    },
  };
};

const request = (
  bff,
  path,
  { method = "POST", origin = bff.origin, headers = {}, body } = {},
) => {
  const finalHeaders = new Headers(headers);
  if (body !== undefined && !finalHeaders.has("Content-Type")) {
    finalHeaders.set("Content-Type", "application/json");
  }
  if (origin !== null) finalHeaders.set("Origin", origin);
  return fetch(`${bff.origin}${path}`, {
    method,
    headers: finalHeaders,
    body: body === undefined ? undefined : typeof body === "string" ? body : JSON.stringify(body),
  });
};

const SESSIONS_PATH = "/api/avintra/voice/sessions";

test("proxies create and end requests with server-side credentials and security headers", async () => {
  const bff = await startBff();
  try {
    const create = await request(bff, SESSIONS_PATH, { body: { variables: { plan: "pro" } } });
    assert.equal(create.status, 200);
    const createText = await create.text();
    assert.equal(createText.includes("av-widget-secret"), false);
    assert.deepEqual(JSON.parse(createText), {
      data: {
        conversationId: "conv-1",
        serverUrl: "wss://room.example.com",
        clientToken: "caller-token",
      },
    });
    assert.equal(create.headers.get("cache-control"), "no-store");
    assert.equal(create.headers.get("x-content-type-options"), "nosniff");
    assert.match(create.headers.get("content-security-policy") ?? "", /default-src 'none'/);
    assert.equal(create.headers.get("access-control-allow-origin"), null);

    assert.equal(bff.upstreamCalls.length, 1);
    assert.equal(bff.upstreamCalls[0].url, `${WORKSPACE_URL}/assist/voice/widget/sessions`);
    assert.equal(bff.upstreamCalls[0].init.method, "POST");
    assert.equal(bff.upstreamCalls[0].init.headers["X-API-KEY"], "av-widget-secret");
    assert.equal(bff.upstreamCalls[0].init.headers["X-TENANT-ID"], "tenant-1");
    assert.equal(bff.upstreamCalls[0].init.headers["X-Widget-Origin"], bff.origin);
    assert.deepEqual(JSON.parse(bff.upstreamCalls[0].init.body), {
      variables: { plan: "pro" },
    });

    const end = await request(bff, `${SESSIONS_PATH}/conv-1/end`);
    assert.equal(end.status, 200);
    assert.deepEqual(await end.json(), { data: true });
    assert.equal(bff.upstreamCalls.length, 2);
    assert.equal(
      bff.upstreamCalls[1].url,
      `${WORKSPACE_URL}/assist/voice/widget/sessions/conv-1/end`,
    );
    assert.equal(bff.upstreamCalls[1].init.headers["X-API-KEY"], "av-widget-secret");
    assert.equal(bff.upstreamCalls[1].init.body, undefined);
  } finally {
    await bff.close();
  }
});

test("routes multiple agents by base path to their own keys", async () => {
  const bff = await startBff({
    env: (origin) => ({
      AVINTRA_WIDGET_AGENTS: JSON.stringify([
        {
          basePath: "/api/avintra/voice/sales",
          apiKey: "sales-secret",
          allowedOrigins: [origin],
        },
        {
          basePath: "/api/avintra/voice/support",
          apiKey: "support-secret",
          allowedOrigins: ["https://support.example.com"],
        },
      ]),
    }),
  });
  try {
    const sales = await request(bff, "/api/avintra/voice/sales/sessions", { body: {} });
    assert.equal(sales.status, 200);
    assert.equal(bff.upstreamCalls[0].init.headers["X-API-KEY"], "sales-secret");
    assert.equal(bff.upstreamCalls[0].init.headers["X-Widget-Origin"], bff.origin);

    const salesEnd = await request(bff, "/api/avintra/voice/sales/sessions/conv-9/end");
    assert.equal(salesEnd.status, 200);
    assert.equal(bff.upstreamCalls[1].init.headers["X-API-KEY"], "sales-secret");

    const support = await request(bff, "/api/avintra/voice/support/sessions", { body: {} });
    assert.equal(support.status, 403);
    assert.equal(bff.upstreamCalls.length, 2);

    const unknown = await request(bff, "/api/avintra/voice/other/sessions", { body: {} });
    assert.equal(unknown.status, 404);
  } finally {
    await bff.close();
  }
});

test("requires a same-origin request and an allowed origin", async () => {
  const bff = await startBff({
    env: (origin) => ({
      AVINTRA_WIDGET_ORIGINS: `https://other.example.com, ${origin}`,
    }),
  });
  try {
    assert.equal((await request(bff, SESSIONS_PATH, { origin: null, body: {} })).status, 403);
    assert.equal(
      (await request(bff, SESSIONS_PATH, { origin: "https://evil.example", body: {} })).status,
      403,
    );
    assert.equal(
      (
        await request(bff, SESSIONS_PATH, {
          headers: { "Sec-Fetch-Site": "cross-site" },
          body: {},
        })
      ).status,
      403,
    );
    assert.equal(bff.upstreamCalls.length, 0);

    const viaReferer = await request(bff, SESSIONS_PATH, {
      origin: null,
      headers: { Referer: `${bff.origin}/checkout` },
      body: {},
    });
    assert.equal(viaReferer.status, 200);
    assert.equal(bff.upstreamCalls.length, 1);
    assert.equal(bff.upstreamCalls[0].init.headers["X-Widget-Origin"], bff.origin);
  } finally {
    await bff.close();
  }
});

test("rate-limits per client and honors forwarded IPs only when trusted", async () => {
  const trusted = await startBff({
    env: {
      AVINTRA_WIDGET_RATE_LIMIT_MAX: "2",
      AVINTRA_WIDGET_RATE_LIMIT_WINDOW_MS: "60000",
      AVINTRA_WIDGET_TRUST_PROXY: "true",
    },
  });
  try {
    const clientOne = { headers: { "X-Real-IP": "203.0.113.1" } };
    assert.equal((await request(trusted, SESSIONS_PATH, { ...clientOne, body: {} })).status, 200);
    assert.equal((await request(trusted, SESSIONS_PATH, { ...clientOne, body: {} })).status, 200);
    assert.equal((await request(trusted, SESSIONS_PATH, { ...clientOne, body: {} })).status, 429);
    assert.equal(trusted.upstreamCalls.length, 2);
    const clientTwo = await request(trusted, SESSIONS_PATH, {
      headers: { "X-Real-IP": "203.0.113.2" },
      body: {},
    });
    assert.equal(clientTwo.status, 200);
  } finally {
    await trusted.close();
  }

  const untrusted = await startBff({
    env: { AVINTRA_WIDGET_RATE_LIMIT_MAX: "1" },
  });
  try {
    assert.equal(
      (
        await request(untrusted, SESSIONS_PATH, {
          headers: { "X-Real-IP": "203.0.113.1" },
          body: {},
        })
      ).status,
      200,
    );
    assert.equal(
      (
        await request(untrusted, SESSIONS_PATH, {
          headers: { "X-Real-IP": "203.0.113.2" },
          body: {},
        })
      ).status,
      429,
    );
  } finally {
    await untrusted.close();
  }
});

test("runs the optional authorize hook before forwarding", async () => {
  const contexts = [];
  const bff = await startBff({
    authorize: (context) => {
      contexts.push(context);
      return context.req.headers["x-host-session"] === "ok";
    },
  });
  try {
    const denied = await request(bff, SESSIONS_PATH, {
      headers: { "X-Host-Session": "no" },
      body: {},
    });
    assert.equal(denied.status, 403);
    assert.equal(bff.upstreamCalls.length, 0);

    const allowed = await request(bff, SESSIONS_PATH, {
      headers: { "X-Host-Session": "ok" },
      body: {},
    });
    assert.equal(allowed.status, 200);
    assert.equal(bff.upstreamCalls.length, 1);
    assert.equal(contexts.length, 2);
    assert.equal(contexts[1].action, "createSession");
    assert.equal(contexts[1].origin, bff.origin);
    assert.equal(contexts[1].agent.apiKey, "av-widget-secret");
  } finally {
    await bff.close();
  }
});

test("validates variables and body size before forwarding", async () => {
  const bff = await startBff();
  try {
    const invalidBodies = [
      "{not-json",
      { variables: [] },
      { variables: { plan: 3 } },
      { variables: { plan: "x".repeat(501) } },
      {
        variables: Object.fromEntries(
          Array.from({ length: 21 }, (_, index) => [`plan${index}`, "value"]),
        ),
      },
      {
        variables: Object.fromEntries(
          Array.from({ length: 9 }, (_, index) => [`plan${index}`, "x".repeat(500)]),
        ),
      },
    ];
    for (const body of invalidBodies) {
      const response = await request(bff, SESSIONS_PATH, { body });
      assert.equal(response.status, 400);
    }
    const oversized = await request(bff, SESSIONS_PATH, {
      body: JSON.stringify({ variables: { plan: "x".repeat(9000) } }),
    });
    assert.equal(oversized.status, 413);
    assert.equal(bff.upstreamCalls.length, 0);
  } finally {
    await bff.close();
  }
});

test("maps upstream credential, server, and network errors to a generic message", async () => {
  let call = 0;
  const bff = await startBff({
    fetchImpl: async () => {
      call += 1;
      if (call === 1) return jsonResponse({ message: "invalid key av-widget-secret" }, 401);
      if (call === 2) return jsonResponse({ message: "forbidden av-widget-secret" }, 403);
      if (call === 3) return jsonResponse({ message: "boom av-widget-secret" }, 500);
      if (call === 4) throw new Error("network down av-widget-secret");
      return jsonResponse(
        { message: "Variable 'plan' is not configured for this agent." },
        422,
      );
    },
  });
  try {
    for (let index = 0; index < 4; index += 1) {
      const response = await request(bff, SESSIONS_PATH, { body: {} });
      assert.equal(response.status, 502);
      const text = await response.text();
      assert.equal(text.includes("av-widget-secret"), false);
      assert.deepEqual(JSON.parse(text), { message: "The voice assistant is unavailable." });
    }

    const invalidVariables = await request(bff, SESSIONS_PATH, { body: {} });
    assert.equal(invalidVariables.status, 422);
    assert.deepEqual(await invalidVariables.json(), {
      message: "Variable 'plan' is not configured for this agent.",
    });
  } finally {
    await bff.close();
  }
});
