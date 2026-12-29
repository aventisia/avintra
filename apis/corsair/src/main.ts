/**
 * Corsair Sidecar API Server — INTERNAL ONLY
 *
 * This sidecar is backend-only infrastructure for the Worc Platform. It is NOT
 * exposed to end users and must be deployed in a private, isolated network behind
 * the Workspace API proxy. All endpoints are accessed exclusively via the backend
 * Workspace API (`CorsairInvokeService`), and end users interact only with the
 * generated plugin action configurations through the Studio UI.
 *
 * SECURITY NOTE: This sidecar has no authentication layer because it assumes
 * network isolation (private deployment network). Do NOT expose this to the
 * public internet; always route requests through the Workspace API proxy.
 */

import dotenv from "dotenv";
import express from "express";
import {
  toExpressHandler,
  PermissionRequiredError,
  AuthMissingError,
  getStructuredSchema,
} from "corsair";
import { getConnectStatusForTenant } from "corsair/hub";
import { fetch as undiciFetch, ProxyAgent } from "undici";
import {
  corsair,
  plugins,
  ensurePluginLoaded,
  isOAuthPlugin,
  isOAuthTwoPlugin,
  getPluginMeta,
  parseOAuthState,
  resolveBasePluginId,
  resolveRegisteredPluginId,
} from "./corsair.js";
import { runPluginShards } from "./plugin-shards.js";
import { resolveSupabaseProjectRef } from "./supabase-project-ref.js";
import { isKnownPlugin } from "./plugins.js";
import type { CorsairTool } from "./dcp-generator/tools.js";
import { parseAliasId } from "./alias.js";
import { composeChatMessages } from "./chat-messages.js";
import { KEY_CHECK_ACTIONS, testConnection } from "./connection-test.js";
import {
  backfillIntegrationAlias,
  deleteIntegrationCredentials,
  writeIntegrationKeys,
} from "./integration-keys.js";
import {
  validatePayload,
  isReadAction,
  normalizeInvokeError,
  describeError,
} from "./validation.js";

// --- Variable selection precedence ---
// Config is resolved in this order (highest wins):
//   1. System environment variables (server: systemd Environment=/EnvironmentFile=;
//      local: setx /M or $env:). These are authoritative.
//   2. .env.local  (local dev overrides, gitignored)
//   3. .env        (committed defaults)
// dotenv never overrides an already-set variable, so anything present in the
// process environment wins over both .env files. This keeps the server and
// local dev on the same config source.
dotenv.config({ path: ".env" });
dotenv.config({ path: ".env.local" });

// --- Proxy-aware fetch for corporate networks ---
// Node's native fetch does not honour http_proxy / https_proxy. We route outbound
// requests through undici when a proxy is configured, matching curl's behaviour.
const proxyUrl =
  process.env.https_proxy ||
  process.env.HTTPS_PROXY ||
  process.env.http_proxy ||
  process.env.HTTP_PROXY;
const proxyAgent = proxyUrl ? new ProxyAgent({ uri: proxyUrl }) : undefined;
if (proxyAgent) {
  const nativeFetch = globalThis.fetch;
  globalThis.fetch = (input: any, init?: any) =>
    undiciFetch(input, { ...init, dispatcher: proxyAgent } as any) as any;
  console.log(`[corsair:proxy] using proxy ${proxyUrl}`);
}

const app = express();
const port = Number(process.env.PORT || 4006);
// INTERNAL base used for self-referenced URLs and as a fallback when the public
// workspace app URL cannot be derived. This is the sidecar's OWN API URL
// (CORSAIR_API_BASE_URL), used only by the .NET backend — never by the browser.
const internalSidecarUrl =
  process.env.CORSAIR_API_BASE_URL || `http://localhost:${port}`;
// PUBLIC workspace app URL used to redirect the browser after OAuth completes
// and to scope CORS. Derive it from APP_BASE_URL (single source of truth),
// falling back to the backend base URL only when APP_BASE_URL is unset.
const publicWorkspaceBaseUrl = process.env.APP_BASE_URL
  ? `https://${process.env.APP_BASE_URL}/workspace`
  : internalSidecarUrl;

// REQUIRED: express.json() must run BEFORE the Corsair route.
app.use(express.json());

// --- CORS (strict) ---
// The sidecar is internal-only. Browser-facing OAuth endpoints are reached via
// top-level navigation (redirects), not XHR, so CORS is not required for them.
// For any XHR, only allow the configured workspace origin.
const allowedOrigin = publicWorkspaceBaseUrl;
app.use((req, res, next) => {
  const origin = req.get("origin");
  if (origin && origin === allowedOrigin) {
    res.setHeader("Access-Control-Allow-Origin", origin);
    res.setHeader("Access-Control-Allow-Methods", "GET,POST,DELETE,OPTIONS");
    res.setHeader("Access-Control-Allow-Headers", "Content-Type");
  }
  if (req.method === "OPTIONS") return res.sendStatus(204);
  next();
});

// --- List all available tools across registered plugins ---
// Mount BEFORE the catch-all Corsair handler, which uses app.use and would otherwise 404 this path.
// Sharded: each child imports a slice of the registry and exits, so this never
// needs the whole registry resident in one heap. The registry is fixed per
// deploy, so the merged list is memoized for the life of the process instead
// of forking shard children on every call.
let cachedTools: CorsairTool[] | null = null;
const pluginToolsCache = new Map<string, CorsairTool[]>();
const PLUGIN_ID_PATTERN = /^[a-z0-9][a-z0-9_-]*$/;

function parsePluginsQuery(value: unknown): string[] | null {
  if (value === undefined) return null;
  const raw = Array.isArray(value) ? value.join(",") : String(value);
  const ids = raw
    .split(",")
    .map((id) => id.trim().toLowerCase())
    .filter(Boolean);
  return [...new Set(ids)];
}

function addToolsToCache(tools: readonly CorsairTool[]): void {
  for (const tool of tools) {
    const key = tool.plugin.toLowerCase();
    const cached = pluginToolsCache.get(key);
    if (cached) {
      if (!cached.some((existing) => existing.path === tool.path))
        cached.push(tool);
    } else pluginToolsCache.set(key, [tool]);
  }
}

app.get("/api/corsair/tools", async (req, res) => {
  try {
    const requested = parsePluginsQuery(req.query.plugins);
    if (requested === null) {
      if (!cachedTools) {
        cachedTools = (await runPluginShards<CorsairTool[]>("tools")).flat();
        const have = new Set(pluginToolsCache.keys());
        addToolsToCache(
          cachedTools.filter((tool) => !have.has(tool.plugin.toLowerCase())),
        );
      }
      res.json({ tools: cachedTools, count: cachedTools.length });
      return;
    }
    const valid = requested.filter((id) => {
      if (id.length > 64 || !PLUGIN_ID_PATTERN.test(id)) {
        const safe = id.slice(0, 64).replaceAll(/[^a-z0-9_-]/g, "?");
        console.warn(`[corsair:tools] skipping invalid plugin id: ${safe}`);
        return false;
      }
      if (!isKnownPlugin(id)) {
        console.warn(`[corsair:tools] skipping unknown plugin: ${id}`);
        return false;
      }
      return true;
    });
    if (valid.length === 0) {
      res.json({ tools: [], count: 0 });
      return;
    }
    if (cachedTools) {
      const wanted = new Set(valid);
      const filtered = cachedTools.filter((tool) =>
        wanted.has(tool.plugin.toLowerCase()),
      );
      res.json({ tools: filtered, count: filtered.length });
      return;
    }
    const missing = valid.filter((id) => !pluginToolsCache.has(id));
    if (missing.length > 0) {
      const shards = await runPluginShards<CorsairTool[]>("tools", {}, missing);
      addToolsToCache(shards.flat());
      for (const id of missing) pluginToolsCache.set(id, pluginToolsCache.get(id) ?? []);
    }
    const tools = valid.flatMap((id) => pluginToolsCache.get(id) ?? []);
    res.json({ tools, count: tools.length });
  } catch (err: any) {
    res.status(500).json({ error: err?.message ?? String(err) });
  }
});

// --- Connect page (manual.baseUrl) ---
// Browser lands here with ?state=... after createLink. Resolve to the OAuth URL
// and render a minimal consent page before sending the user to the provider.
app.get("/connect", async (req, res) => {
  const state = req.query.state as string | undefined;
  if (!state) return res.status(400).send("Missing state.");
  try {
    const statePlugin = parseOAuthState(state)?.plugin;
    if (statePlugin) await ensurePluginLoaded(statePlugin);
    const resolved = await corsair.manage.connect.resolve(state);
    const pluginId = (resolved as any).plugin as string | undefined;
    const oauthUrl = (resolved as any).oauthUrl as string | undefined;
    if (!pluginId || !oauthUrl) {
      return res
        .status(400)
        .send("Invalid connect state: missing plugin or OAuth URL.");
    }

    const meta = getPluginMeta(pluginId);
    if (!meta?.oauthConfig) {
      return res.status(400).send(`Plugin ${pluginId} does not support OAuth.`);
    }

    // Skip the intermediate consent page and send the user directly to the
    // provider's OAuth authorization URL. The provider already shows the
    // service being connected and the requested scopes.
    return res.redirect(oauthUrl);
  } catch (err) {
    res.status(400).send(err instanceof Error ? err.message : String(err));
  }
});

// --- OAuth callback (manual.redirectUri) ---
// Provider redirects here with ?code=...&state=...; Corsair stores tokens per tenant.
// We then redirect the browser back to the workspace app with the result.
app.get("/api/oauth/callback", async (req, res) => {
  const code = req.query.code as string | undefined;
  const state = req.query.state as string | undefined;
  if (!code || !state) return res.status(400).send("Missing code or state.");
  try {
    const statePlugin = parseOAuthState(state)?.plugin;
    if (statePlugin) await ensurePluginLoaded(statePlugin);
    const result = await corsair.manage.connect.oauthCallback({ code, state });
    const pluginId = result.plugin;
    const tenantId = result.tenantId;
    const redirectUrl = `${publicWorkspaceBaseUrl}/configure/vault/oauth-callback?oauth_success=true&plugin=${encodeURIComponent(pluginId)}&credentialId=${encodeURIComponent(tenantId)}`;
    res.redirect(redirectUrl);
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    console.error("[corsair:oauth] callback failed:", message);
    // Best-effort decode of plugin/tenant from the signed state for a useful redirect.
    const decoded = parseOAuthState(state);
    const pluginId = decoded?.plugin ?? "unknown";
    const tenantId = decoded?.tenantId ?? "unknown";
    const redirectUrl = `${publicWorkspaceBaseUrl}/configure/vault/oauth-callback?oauth_error=${encodeURIComponent(message)}&plugin=${encodeURIComponent(pluginId)}&credentialId=${encodeURIComponent(tenantId)}`;
    res.redirect(redirectUrl);
  }
});

// --- Suppress Corsair hub warnings for internal sidecar usage ---
// The SDK logs a warning when BYO subscribe is used without a configured hub.
// We don't use the real-time hub in this sidecar, so downgrade it to a debug log.
const originalStderr = process.stderr.write.bind(process.stderr);
process.stderr.write = (chunk: any, ...args: any[]) => {
  const text = typeof chunk === "string" ? chunk : (chunk?.toString?.() ?? "");
  if (
    text.includes("[corsair:oauth] BYO subscribe failed") &&
    text.includes("HubNotConfiguredError")
  ) {
    console.debug(
      "[corsair:oauth] hub not configured (expected for internal sidecar; real-time features disabled)",
    );
    return true;
  }
  return originalStderr(chunk, ...(args as [any]));
};

// --- Mint a connect link for a tenant (called by the .NET backend) ---
// OAuth plugins only; API-key plugins use POST /credentials instead.
app.post("/connect/link", async (req, res) => {
  const { tenantId, plugin } = req.body ?? {};
  if (!tenantId) return res.status(400).json({ error: "tenantId required" });
  if (!plugin) return res.status(400).json({ error: "plugin required" });
  const pluginId = String(plugin).toLowerCase();
  await ensurePluginLoaded(pluginId);
  if (!isOAuthPlugin(pluginId)) {
    return res
      .status(400)
      .json({ error: `Plugin ${pluginId} does not support OAuth` });
  }
  try {
    const link = await corsair.manage.connect.createLink({
      plugin: pluginId,
      tenantId,
    });
    res.json({
      plugin: pluginId,
      tenantId,
      // The tenantId is the stable connection handle the backend persists.
      connectionId: tenantId,
      connectUrl: link.connectUrl,
      expiresAt: link.expiresAt,
    });
  } catch (err: any) {
    res
      .status(500)
      .json({ error: err?.code ?? "unknown", message: err?.message });
  }
});

// --- Check whether a tenant has connected a plugin ---
app.post("/connect/status", async (req, res) => {
  const { tenantId, plugin } = req.body ?? {};
  if (!tenantId) return res.status(400).json({ error: "tenantId required" });
  if (!plugin) return res.status(400).json({ error: "plugin required" });
  try {
    await ensurePluginLoaded(String(plugin));
    const status = await corsair.manage.connectionStatus.get({ tenantId });
    const state = status[plugin] ?? "not_connected";
    res.json({
      plugin,
      tenantId,
      connectionId: tenantId,
      state,
      connected: state === "connected",
    });
  } catch (err: any) {
    res
      .status(500)
      .json({ error: err?.code ?? "unknown", message: err?.message });
  }
});

// --- Check whether a tenant has connected one plugin (Vault list path) ---
// Same request/response contract as POST /connect/status, but evaluates only the
// requested plugin. Parity with the full status is verified per credential against
// this route, not on the request path; the full status stays the path used by the
// connect, reconnect and test flows.
async function getScopedConnectionState(
  tenantId: string,
  pluginId: string,
): Promise<string> {
  const status = await getConnectStatusForTenant(corsair, tenantId, {
    pluginIds: [pluginId],
  });
  const entry = status.plugins.find(
    (candidate) => candidate.plugin === pluginId,
  );
  if (!entry) return "not_connected";
  return entry.connected
    ? "connected"
    : entry.status === "missing_integration"
      ? "missing_credentials"
      : "not_connected";
}

const SCOPED_PLUGIN_ID_PATTERN = /^[a-z0-9][a-z0-9_-]*$/;

app.post("/connect/status/scoped", async (req, res) => {
  const { tenantId, plugin } = req.body ?? {};
  if (!tenantId) return res.status(400).json({ error: "tenantId required" });
  if (!plugin) return res.status(400).json({ error: "plugin required" });
  if (typeof tenantId !== "string" || typeof plugin !== "string") {
    return res.status(400).json({ error: "Invalid request" });
  }
  const scopedTenantId = tenantId.trim();
  if (!scopedTenantId)
    return res.status(400).json({ error: "tenantId required" });
  if (scopedTenantId.length > 128) {
    return res.status(400).json({ error: "Invalid request" });
  }
  const pluginId = plugin.trim().toLowerCase();
  if (!pluginId) return res.status(400).json({ error: "plugin required" });
  if (pluginId.length > 64 || !SCOPED_PLUGIN_ID_PATTERN.test(pluginId)) {
    return res.status(400).json({ error: "Invalid plugin" });
  }
  await ensurePluginLoaded(pluginId);
  if (!isOAuthPlugin(pluginId) && !isOAuthTwoPlugin(pluginId)) {
    return res
      .status(400)
      .json({ error: `Plugin ${pluginId} does not support OAuth` });
  }
  try {
    const state = await getScopedConnectionState(scopedTenantId, pluginId);
    res.json({
      plugin: pluginId,
      tenantId: scopedTenantId,
      connectionId: scopedTenantId,
      state,
      connected: state === "connected",
    });
  } catch (err: any) {
    res
      .status(500)
      .json({ error: err?.code ?? "unknown", message: err?.message });
  }
});

// --- Store tenant-scoped OAuth integration keys for a plugin instance ---
// `plugin` is either a base plugin id or a per-credential instance id
// (`<base-plugin>__<credential-id>`). These are the client_id / client_secret /
// redirect_url that Corsair uses to drive the OAuth flow and refresh tokens for
// that credential only.
app.post("/integration-keys", async (req, res) => {
  const { plugin, tenantId, clientId, clientSecret, redirectUrl } =
    req.body ?? {};
  if (!plugin || !tenantId || !clientId || !clientSecret || !redirectUrl) {
    return res.status(400).json({
      error:
        "plugin, tenantId, clientId, clientSecret, and redirectUrl required",
    });
  }

  const pluginId = String(plugin).toLowerCase();
  await ensurePluginLoaded(pluginId);
  if (!isOAuthPlugin(pluginId)) {
    return res
      .status(400)
      .json({ error: `Plugin ${pluginId} does not support OAuth` });
  }

  // IMPORTANT NOTE: an instance id is bound to the credential it was derived
  // from; refusing a mismatched tenant keeps one credential's app settings from
  // ever being written into another credential's row.
  const parsedAlias = parseAliasId(pluginId);
  if (
    parsedAlias &&
    parsedAlias.credentialId !==
      String(tenantId).replaceAll("-", "").toLowerCase()
  ) {
    return res
      .status(400)
      .json({ error: "plugin instance does not belong to tenantId" });
  }

  try {
    await writeIntegrationKeys(pluginId, clientId, clientSecret, redirectUrl);

    res.json({ success: true, plugin: pluginId, tenantId });
  } catch (err: any) {
    console.error(
      "[corsair:integration-keys] failed:",
      err?.message ?? String(err),
    );
    res.status(500).json({ error: err?.message ?? String(err) });
  }
});

// --- Copy a credential's existing base-row connection data onto its instance row ---
// Used once at Workspace API startup so credentials saved before per-credential
// isolation keep their OAuth app settings and tokens without reconnecting.
app.post("/integration-keys/backfill", async (req, res) => {
  const { plugin, tenantId } = req.body ?? {};
  if (!plugin || !tenantId) {
    return res.status(400).json({ error: "plugin and tenantId required" });
  }

  const pluginId = String(plugin).toLowerCase();
  await ensurePluginLoaded(pluginId);
  if (parseAliasId(pluginId) || !isOAuthPlugin(pluginId)) {
    return res
      .status(400)
      .json({ error: `Plugin ${pluginId} is not a base OAuth plugin` });
  }

  try {
    const result = await backfillIntegrationAlias(pluginId, String(tenantId));
    res.json({ success: true, ...result });
  } catch (err: any) {
    console.error(
      "[corsair:integration-keys] backfill failed:",
      err?.message ?? String(err),
    );
    res.status(500).json({ error: err?.message ?? String(err) });
  }
});

// --- Mirror an API-key credential into Corsair (vault already owns the copy) ---
app.post("/credentials", async (req, res) => {
  const { connectionId, plugin, credentials } = req.body ?? {};
  if (
    !connectionId ||
    !plugin ||
    !credentials ||
    typeof credentials !== "object"
  ) {
    return res
      .status(400)
      .json({ error: "connectionId, plugin, and credentials required" });
  }
  const pluginId = String(plugin).toLowerCase();
  await ensurePluginLoaded(pluginId);
  const pluginNames = plugins.map((p) => (p as any).id as string);
  if (!pluginNames.includes(pluginId)) {
    return res.status(400).json({ error: `Unsupported plugin: ${plugin}` });
  }
  try {
    const tenant = corsair.withTenant(connectionId) as any;
    const keyManager = tenant[pluginId].keys as Record<
      string,
      (value: string) => Promise<void>
    >;
    for (const [field, value] of Object.entries(
      credentials as Record<string, unknown>,
    )) {
      if (typeof value !== "string" || value.length === 0) continue;
      const normalizedField =
        {
          apikey: "api_key",
          accesstoken: "access_token",
          apitoken: "api_token",
          clientid: "client_id",
          clientsecret: "client_secret",
          redirecturl: "redirect_url",
        }[field.replaceAll("_", "").toLowerCase()] ?? field;
      const setter = keyManager[`set_${normalizedField}`];
      if (typeof setter !== "function") {
        // Non-credential config fields (base URL, org ID, etc.) have no key-manager
        // setter. Skip them rather than failing the whole mirror.
        continue;
      }
      await setter(value);
    }
    res.json({ success: true, connectionId, plugin: pluginId });
  } catch (err: any) {
    res
      .status(500)
      .json({ success: false, error: err?.message ?? String(err) });
  }
});

app.post("/credentials/test", async (req, res) => {
  const { connectionId, plugin } = req.body ?? {};
  if (!connectionId || !plugin) {
    return res
      .status(400)
      .json({ status: "Unknown", reason: "connectionId and plugin required" });
  }

  const pluginId = String(plugin).toLowerCase();
  await ensurePluginLoaded(pluginId);
  if (!plugins.some((registered) => (registered as any).id === pluginId)) {
    return res
      .status(400)
      .json({ status: "Unknown", reason: `Unsupported plugin: ${plugin}` });
  }

  try {
    const status = await corsair.manage.connectionStatus.get({
      tenantId: String(connectionId),
    });
    const keyCheckAction = KEY_CHECK_ACTIONS[pluginId];
    return res.json(
      await testConnection({
        state: String(status[pluginId] ?? "not_connected"),
        isOAuth: isOAuthPlugin(pluginId) || isOAuthTwoPlugin(pluginId),
        checkKey: keyCheckAction
          ? () => {
              let call: any = (corsair.withTenant(String(connectionId)) as any)[pluginId].api;
              for (const part of keyCheckAction.split(".")) call = call[part];
              return call({});
            }
          : undefined,
      }),
    );
  } catch {
    return res.json({
      status: "Unknown",
      reason: "Connection test unavailable.",
    });
  }
});

// --- Remove a credential's mirrored connection data from Corsair ---
// Per-credential instance rows are deleted together with their connection data;
// base plugin rows are shared and are only cleared. The row is resolved by name
// because account rows reference its generated UUID id.
app.delete("/credentials", async (req, res) => {
  const { connectionId, plugin } = req.body ?? {};
  if (!connectionId || !plugin) {
    return res.status(400).json({ error: "connectionId and plugin required" });
  }

  const pluginId = String(plugin).toLowerCase();
  await ensurePluginLoaded(pluginId);
  const parsedAlias = parseAliasId(pluginId);
  if (parsedAlias) {
    if (!getPluginMeta(pluginId)) {
      return res.status(400).json({ error: `Unsupported plugin: ${plugin}` });
    }
    if (
      parsedAlias.credentialId !==
      String(connectionId).replaceAll("-", "").toLowerCase()
    ) {
      return res
        .status(400)
        .json({ error: "plugin instance does not belong to connectionId" });
    }
  } else if (!plugins.some((registered) => registered.id === pluginId)) {
    return res.status(400).json({ error: `Unsupported plugin: ${plugin}` });
  }

  try {
    await deleteIntegrationCredentials(pluginId, String(connectionId));
    return res.status(204).send();
  } catch (err: any) {
    console.error(
      "[corsair:credentials] clear failed:",
      err?.message ?? String(err),
    );
    return res.status(500).json({ error: err?.message ?? String(err) });
  }
});

// --- Invoke a Corsair tool using a stored credential ---
// IMPORTANT NOTE: this endpoint does not check who may use `connectionId`. It is
// private to the deployment network, and both callers (Workspace API and LLM
// Pipeline) must confirm the user's access to the credential before calling it.
app.post("/api/corsair/invoke", async (req, res) => {
  const { connectionId, plugin, action, classifyProviderErrors } = req.body ?? {};
  let payload = req.body?.payload ?? {};
  const pluginId = String(plugin).toLowerCase();
  if (!connectionId || !pluginId || !action) {
    return res.status(400).json({
      success: false,
      error: "connectionId, plugin, and action required",
    });
  }
  await ensurePluginLoaded(pluginId);
  const pluginNames = plugins.map((p) => (p as any).id as string);
  if (!pluginNames.includes(pluginId)) {
    return res
      .status(400)
      .json({ success: false, error: `Unsupported plugin: ${plugin}` });
  }

  const parts = String(action).split(".");
  const pluginInstanceId = resolveRegisteredPluginId(pluginId, connectionId);
  const tenant = corsair.withTenant(connectionId) as any;
  let fn: any = tenant[pluginInstanceId]?.api;
  for (const part of parts) fn = fn?.[part];
  if (typeof fn !== "function")
    return res
      .status(400)
      .json({ success: false, error: `Unknown action: ${pluginId}.${action}` });

  if (
    req.body?.readOnly === true &&
    !isReadAction(plugins.find((p) => (p as any).id === resolveBasePluginId(pluginId)), parts.join("."))
  ) {
    return res.status(403).json({
      success: false,
      error: `${pluginId}.${action} is not a read action`,
    });
  }

  // Validate the payload against the plugin's declared input schema before
  // dispatching to the provider SDK. This prevents malformed/oversized input
  // (and path/URL injection via interpolated fields) from reaching the provider.
  const schema = getStructuredSchema(corsair, `${pluginId}.api.${action}`);
  if (
    pluginId === "supabase" &&
    (schema?.input as any)?.fields?.ref &&
    (typeof payload?.ref !== "string" || payload.ref === "")
  ) {
    const listAllProjects = tenant[pluginInstanceId]?.api?.projects?.listAllProjects;
    const resolved =
      typeof listAllProjects === "function"
        ? await resolveSupabaseProjectRef(listAllProjects)
        : { error: "Missing required field 'ref' (Supabase project ref)" };
    if ("error" in resolved) {
      console.error(`[corsair:invoke] ${pluginId}.${action} rejected: ${resolved.error}`);
      return res.status(400).json({
        success: false,
        error: "Invalid tool input",
        details: resolved.error,
      });
    }
    payload = { ...payload, ref: resolved.ref };
  }
  payload = composeChatMessages(schema?.input, payload);
  const validationErrors = validatePayload(schema?.input, payload);
  if (validationErrors.length > 0) {
    console.error(
      `[corsair:invoke] ${pluginId}.${action} rejected: invalid_input — ${validationErrors.join("; ")}`,
    );
    return res.status(400).json({
      success: false,
      error: "Invalid tool input",
      details: validationErrors.join("; "),
    });
  }

  const startedAt = Date.now();

  try {
    const result = await fn(payload);
    res.json({ success: true, data: result });
  } catch (err: any) {
    if (err instanceof PermissionRequiredError) {
      return res
        .status(202)
        .json({ success: false, approvalRequired: true, message: err.message });
    }
    if (err instanceof AuthMissingError) {
      return res.status(401).json({
        success: false,
        needsConnect: true,
        plugin: resolveBasePluginId(err.pluginId),
        authType: err.authType,
        message: err.message,
      });
    }
    const normalized = normalizeInvokeError(err, {
      classifyProviderErrors: classifyProviderErrors === true,
    });
    // Log only a sanitized summary — never the raw error object, which can carry
    // the Authorization header / request body containing the live credential.
    // `describeError` adds the error name/message + Node error code (ENOTFOUND,
    // ECONNREFUSED, UND_ERR_CONNECT_TIMEOUT, ...) so a 503 network_error can be
    // told apart from an unexpected plugin exception.
    console.error(
      `[corsair:invoke] ${pluginId}.${action} failed: ${normalized.body.errorType} (${normalized.status}) tenant=${connectionId} in ${Date.now() - startedAt}ms — ${describeError(err)}`,
    );
    res.status(normalized.status).json(normalized.body);
  }
});

// --- Readiness ---
app.get("/health", (_req, res) => res.json({ status: "ok" }));

// --- Status ---
app.get("/dashboard", (_req, res) =>
  res.send("Connected. See /api/corsair/ok for health."),
);

/** Plugin addressed by an SDK management route, when the request names one. */
function pluginIdFromSdkRequest(req: { path: string; body?: any }): string | undefined {
  const parts = req.path.split("/").filter(Boolean);
  if (parts[0] === "plugins" && parts[1]) return decodeURIComponent(parts[1]);
  if (parts.length >= 3 && (parts[2] === "call" || parts[2] === "db")) {
    return decodeURIComponent(parts[1]);
  }
  const bodyPlugin = req.body?.plugin;
  return typeof bodyPlugin === "string" ? bodyPlugin : undefined;
}

// Corsair management handler: serves /connect/links, /connect/resolve,
// /connect/oauth-callback, /ok, etc. Keep this catch-all after the explicit
// routes above so it cannot intercept the custom invoke endpoint. Load the
// plugin named by the route first, because only the explicit routes and this
// middleware know which plugin a lazily loaded registry still owes.
const sdkHandler = toExpressHandler(corsair, { basePath: "/api/corsair" });

app.use("/api/corsair", async (req, res, next) => {
  try {
    const pluginId = pluginIdFromSdkRequest(req);
    if (pluginId) await ensurePluginLoaded(pluginId);
    sdkHandler(req, res, next);
  } catch (err) {
    next(err);
  }
});

app.listen(port, () => {
  // Log the sidecar's OWN listen address (the internal CORSAIR_API_BASE_URL),
  // not WORKSPACE_API_BASE_URL. internalSidecarUrl is only a fallback for
  // self-referenced URLs when APP_BASE_URL is unset.
  console.log(`Corsair APIs listening on ${internalSidecarUrl}`);
});
