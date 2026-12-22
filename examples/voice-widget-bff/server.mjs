import { createServer } from "node:http";
import { pathToFileURL } from "node:url";

const DEFAULT_BASE_PATH = "/api/avintra/voice";
const DEFAULT_RATE_LIMIT_MAX = 30;
const DEFAULT_RATE_LIMIT_WINDOW_MS = 60_000;
const MAX_BODY_BYTES = 8192;
const MAX_VARIABLES = 20;
const MAX_VARIABLE_VALUE_LENGTH = 500;
const MAX_VARIABLES_JSON_LENGTH = 4096;
const MAX_RATE_LIMIT_BUCKETS = 10_000;
const GENERIC_ERROR = "The voice assistant is unavailable.";

class HttpError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

const firstHeader = (value) => (Array.isArray(value) ? value[0] : value);

const normalizeOrigin = (value) => {
  if (typeof value !== "string") return null;
  try {
    const url = new URL(value.trim());
    if (url.protocol !== "http:" && url.protocol !== "https:") return null;
    return url.origin;
  } catch {
    return null;
  }
};

const parseOriginList = (value, label) => {
  const entries = Array.isArray(value) ? value : String(value ?? "").split(",");
  const origins = [];
  for (const entry of entries) {
    const trimmed = typeof entry === "string" ? entry.trim() : "";
    if (!trimmed) continue;
    const origin = normalizeOrigin(trimmed);
    if (!origin) throw new Error(`${label} contains an invalid origin.`);
    if (!origins.includes(origin)) origins.push(origin);
  }
  if (origins.length === 0) throw new Error(`${label} must contain at least one origin.`);
  return origins;
};

const normalizeBasePath = (value) => {
  if (typeof value !== "string") throw new Error("basePath must start with /.");
  const basePath = value.trim().replace(/\/+$/, "");
  if (!basePath.startsWith("/") || basePath === "") throw new Error("basePath must start with /.");
  return basePath;
};

const parsePositiveInt = (value, fallback, label) => {
  if (value === undefined || value === null || String(value).trim() === "") return fallback;
  const parsed = Number(value);
  if (!Number.isInteger(parsed) || parsed <= 0) {
    throw new Error(`${label} must be a positive integer.`);
  }
  return parsed;
};

const parseConfig = (env) => {
  const rawWorkspaceUrl = (env.AVINTRA_WORKSPACE_API_URL ?? "").trim();
  if (!rawWorkspaceUrl) throw new Error("AVINTRA_WORKSPACE_API_URL is required.");
  let workspaceUrl;
  try {
    workspaceUrl = new URL(rawWorkspaceUrl);
  } catch {
    throw new Error("AVINTRA_WORKSPACE_API_URL must be a valid URL.");
  }
  if (workspaceUrl.protocol !== "http:" && workspaceUrl.protocol !== "https:") {
    throw new Error("AVINTRA_WORKSPACE_API_URL must be an http(s) URL.");
  }

  const tenantId = (env.AVINTRA_TENANT_ID ?? "").trim();
  if (!tenantId) throw new Error("AVINTRA_TENANT_ID is required.");

  let agents;
  if (env.AVINTRA_WIDGET_AGENTS) {
    let parsed;
    try {
      parsed = JSON.parse(env.AVINTRA_WIDGET_AGENTS);
    } catch {
      throw new Error("AVINTRA_WIDGET_AGENTS must be valid JSON.");
    }
    if (!Array.isArray(parsed) || parsed.length === 0) {
      throw new Error("AVINTRA_WIDGET_AGENTS must be a non-empty array.");
    }
    const seenBasePaths = new Set();
    agents = parsed.map((entry) => {
      if (!entry || typeof entry !== "object" || Array.isArray(entry)) {
        throw new Error("AVINTRA_WIDGET_AGENTS entries must be objects.");
      }
      const basePath = normalizeBasePath(entry.basePath);
      if (seenBasePaths.has(basePath)) {
        throw new Error(`AVINTRA_WIDGET_AGENTS has duplicate basePath ${basePath}.`);
      }
      seenBasePaths.add(basePath);
      const apiKey = typeof entry.apiKey === "string" ? entry.apiKey.trim() : "";
      if (!apiKey) throw new Error("AVINTRA_WIDGET_AGENTS entries need an apiKey.");
      return {
        basePath,
        apiKey,
        allowedOrigins: parseOriginList(entry.allowedOrigins, "AVINTRA_WIDGET_AGENTS allowedOrigins"),
      };
    });
  } else {
    const apiKey = (env.AVINTRA_WIDGET_API_KEY ?? "").trim();
    if (!apiKey) throw new Error("AVINTRA_WIDGET_API_KEY is required.");
    const originsValue = (env.AVINTRA_WIDGET_ORIGINS ?? "").trim();
    agents = [
      {
        basePath: DEFAULT_BASE_PATH,
        apiKey,
        allowedOrigins: parseOriginList(
          originsValue || (env.AVINTRA_WIDGET_ORIGIN ?? ""),
          originsValue ? "AVINTRA_WIDGET_ORIGINS" : "AVINTRA_WIDGET_ORIGIN",
        ),
      },
    ];
  }

  return {
    workspaceApiUrl: rawWorkspaceUrl.replace(/\/+$/, ""),
    tenantId,
    agents: agents.sort((a, b) => b.basePath.length - a.basePath.length),
    rateLimitMax: parsePositiveInt(
      env.AVINTRA_WIDGET_RATE_LIMIT_MAX,
      DEFAULT_RATE_LIMIT_MAX,
      "AVINTRA_WIDGET_RATE_LIMIT_MAX",
    ),
    rateLimitWindowMs: parsePositiveInt(
      env.AVINTRA_WIDGET_RATE_LIMIT_WINDOW_MS,
      DEFAULT_RATE_LIMIT_WINDOW_MS,
      "AVINTRA_WIDGET_RATE_LIMIT_WINDOW_MS",
    ),
    trustProxy: /^(1|true|yes)$/i.test(String(env.AVINTRA_WIDGET_TRUST_PROXY ?? "").trim()),
  };
};

const readRequestBody = (req) =>
  new Promise((resolve, reject) => {
    const chunks = [];
    let size = 0;
    let settled = false;
    const fail = (status, message) => {
      if (settled) return;
      settled = true;
      reject(new HttpError(status, message));
    };
    req.on("data", (chunk) => {
      if (settled) return;
      size += chunk.length;
      if (size > MAX_BODY_BYTES) {
        req.resume();
        fail(413, "Request body is too large.");
        return;
      }
      chunks.push(chunk);
    });
    req.on("end", () => {
      if (settled) return;
      settled = true;
      if (size === 0) {
        resolve({});
        return;
      }
      try {
        resolve(JSON.parse(Buffer.concat(chunks).toString("utf8")));
      } catch {
        reject(new HttpError(400, "Invalid JSON body."));
      }
    });
    req.on("error", () => fail(400, "Invalid request body."));
  });

const parseVariables = (body) => {
  if (!body || typeof body !== "object" || Array.isArray(body)) {
    throw new HttpError(400, "Invalid request body.");
  }
  if (!Object.prototype.hasOwnProperty.call(body, "variables") || body.variables === undefined) {
    return {};
  }
  const raw = body.variables;
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
    throw new HttpError(400, "Variables must be an object.");
  }
  const entries = Object.entries(raw);
  if (entries.length > MAX_VARIABLES) {
    throw new HttpError(400, `At most ${MAX_VARIABLES} variables can be supplied.`);
  }
  for (const [key, value] of entries) {
    if (!key.trim()) throw new HttpError(400, "Variable names cannot be empty.");
    if (typeof value !== "string") throw new HttpError(400, "Variable values must be strings.");
    if (value.length > MAX_VARIABLE_VALUE_LENGTH) {
      throw new HttpError(
        400,
        `Variable '${key}' cannot exceed ${MAX_VARIABLE_VALUE_LENGTH} characters.`,
      );
    }
  }
  const variables = Object.fromEntries(entries);
  if (JSON.stringify(variables).length > MAX_VARIABLES_JSON_LENGTH) {
    throw new HttpError(400, "Variables payload is too large.");
  }
  return variables;
};

const matchRoute = (pathname, agents) => {
  for (const agent of agents) {
    if (pathname === `${agent.basePath}/sessions`) {
      return { agent, action: "createSession" };
    }
    const prefix = `${agent.basePath}/sessions/`;
    if (!pathname.startsWith(prefix) || !pathname.endsWith("/end")) continue;
    const encoded = pathname.slice(prefix.length, -"/end".length);
    if (!encoded || encoded.includes("/")) continue;
    try {
      const conversationId = decodeURIComponent(encoded);
      if (conversationId) return { agent, action: "endSession", conversationId };
    } catch {
      return null;
    }
  }
  return null;
};

const getRequestOrigin = (req, trustProxy) => {
  const host = firstHeader(req.headers.host);
  if (typeof host !== "string" || !host.trim()) return null;
  let protocol = req.socket?.encrypted ? "https" : "http";
  if (trustProxy) {
    const forwarded = firstHeader(req.headers["x-forwarded-proto"]);
    const candidate =
      typeof forwarded === "string" ? forwarded.split(",")[0].trim().toLowerCase() : "";
    if (candidate === "http" || candidate === "https") protocol = candidate;
  }
  return normalizeOrigin(`${protocol}://${host.trim()}`);
};

const getRequestOriginHeader = (req) => {
  const origin = firstHeader(req.headers.origin);
  if (typeof origin === "string" && origin.trim()) return normalizeOrigin(origin);
  const referer = firstHeader(req.headers.referer);
  if (typeof referer === "string" && referer.trim()) return normalizeOrigin(referer);
  return null;
};

const getClientId = (req, trustProxy) => {
  if (trustProxy) {
    const realIp = firstHeader(req.headers["x-real-ip"]);
    if (typeof realIp === "string" && realIp.trim()) return realIp.trim();
    const forwarded = firstHeader(req.headers["x-forwarded-for"]);
    if (typeof forwarded === "string" && forwarded.trim()) {
      return forwarded.split(",")[0].trim();
    }
  }
  return req.socket?.remoteAddress ?? "unknown";
};

const sendJson = (res, status, body, extraHeaders = {}) => {
  res.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    ...extraHeaders,
  });
  res.end(JSON.stringify(body));
};

/**
 * Builds the reference same-origin BFF handler for the voice widget.
 */
export const createVoiceWidgetBff = ({
  env = process.env,
  fetchImpl = globalThis.fetch,
  authorize,
  now = Date.now,
} = {}) => {
  const config = parseConfig(env);
  if (typeof fetchImpl !== "function") throw new Error("fetchImpl is required.");
  // IMPORTANT NOTE: the rate limit is process-local; use a shared store when running more than one instance.
  const rateLimitBuckets = new Map();

  const takeRateLimitToken = (clientId) => {
    const timestamp = now();
    let bucket = rateLimitBuckets.get(clientId);
    if (!bucket || bucket.resetAt <= timestamp) {
      if (rateLimitBuckets.size >= MAX_RATE_LIMIT_BUCKETS) {
        for (const [key, value] of rateLimitBuckets) {
          if (value.resetAt <= timestamp) rateLimitBuckets.delete(key);
        }
        while (rateLimitBuckets.size >= MAX_RATE_LIMIT_BUCKETS) {
          const oldest = rateLimitBuckets.keys().next().value;
          if (oldest === undefined) break;
          rateLimitBuckets.delete(oldest);
        }
      }
      bucket = { count: 0, resetAt: timestamp + config.rateLimitWindowMs };
      rateLimitBuckets.set(clientId, bucket);
    }
    bucket.count += 1;
    return bucket.count <= config.rateLimitMax;
  };

  return async (req, res) => {
    try {
      const method = (req.method ?? "").toUpperCase();
      const pathname = new URL(req.url ?? "/", "http://localhost").pathname;
      const route = matchRoute(pathname, config.agents);
      if (!route) {
        sendJson(res, 404, { message: "Not found." });
        return;
      }
      if (method !== "POST") {
        sendJson(res, 405, { message: "Method not allowed." }, { Allow: "POST" });
        return;
      }

      const requestOrigin = getRequestOrigin(req, config.trustProxy);
      const origin = getRequestOriginHeader(req);
      const secFetchSite = firstHeader(req.headers["sec-fetch-site"]);
      if (
        !requestOrigin ||
        !origin ||
        origin !== requestOrigin ||
        (typeof secFetchSite === "string" &&
          secFetchSite.trim() !== "" &&
          secFetchSite.trim().toLowerCase() !== "same-origin")
      ) {
        sendJson(res, 403, { message: "This request origin is not allowed." });
        return;
      }
      if (!route.agent.allowedOrigins.includes(origin)) {
        sendJson(res, 403, { message: "This request origin is not allowed." });
        return;
      }
      if (!takeRateLimitToken(getClientId(req, config.trustProxy))) {
        sendJson(res, 429, { message: "Too many requests. Please try again later." });
        return;
      }
      if (authorize) {
        let allowed = false;
        try {
          allowed =
            (await authorize({
              req,
              action: route.action,
              agent: route.agent,
              origin,
              conversationId: route.conversationId,
            })) === true;
        } catch {
          allowed = false;
        }
        if (!allowed) {
          sendJson(res, 403, { message: "Not authorized." });
          return;
        }
      }

      let variables = {};
      if (route.action === "createSession") {
        variables = parseVariables(await readRequestBody(req));
      }

      const upstreamUrl =
        route.action === "createSession"
          ? `${config.workspaceApiUrl}/assist/voice/widget/sessions`
          : `${config.workspaceApiUrl}/assist/voice/widget/sessions/${encodeURIComponent(route.conversationId)}/end`;
      const upstreamInit = {
        method: "POST",
        headers: {
          "X-API-KEY": route.agent.apiKey,
          "X-TENANT-ID": config.tenantId,
          "X-Widget-Origin": origin,
          "Content-Type": "application/json",
          Accept: "application/json",
        },
      };
      if (route.action === "createSession") {
        upstreamInit.body = JSON.stringify({ variables });
      }

      let upstreamResponse;
      try {
        upstreamResponse = await fetchImpl(upstreamUrl, upstreamInit);
      } catch {
        sendJson(res, 502, { message: GENERIC_ERROR });
        return;
      }
      let payload = null;
      try {
        payload = await upstreamResponse.json();
      } catch {
        payload = null;
      }
      if (!upstreamResponse.ok) {
        const status = upstreamResponse.status;
        if (status === 401 || status === 403 || status < 400 || status >= 500) {
          sendJson(res, 502, { message: GENERIC_ERROR });
          return;
        }
        const message =
          payload && typeof payload.message === "string" && payload.message
            ? payload.message
            : GENERIC_ERROR;
        sendJson(res, status, { message });
        return;
      }
      if (
        !payload ||
        typeof payload !== "object" ||
        !Object.prototype.hasOwnProperty.call(payload, "data")
      ) {
        sendJson(res, 502, { message: GENERIC_ERROR });
        return;
      }
      if (route.action === "endSession") {
        sendJson(res, 200, { data: payload.data === true });
        return;
      }
      sendJson(res, 200, { data: payload.data });
    } catch (error) {
      if (error instanceof HttpError) {
        sendJson(res, error.status, { message: error.message });
        return;
      }
      if (!res.headersSent) sendJson(res, 500, { message: GENERIC_ERROR });
      else res.end();
    }
  };
};

const isMain =
  typeof process.argv[1] === "string" &&
  pathToFileURL(process.argv[1]).href === import.meta.url;

if (isMain) {
  const handler = createVoiceWidgetBff();
  const port = parsePositiveInt(process.env.PORT, 3000, "PORT");
  createServer(handler).listen(port, () => {
    console.log(`Voice widget BFF listening on http://localhost:${port}`);
  });
}
