import dotenv from "dotenv";
import { createHmac, timingSafeEqual } from "node:crypto";
import pg from "pg";
import { createCorsair, setupCorsair } from "corsair";
import type { CorsairPlugin } from "corsair/core";
import {
  isKnownPlugin,
  loadPlugin,
} from "./plugins.js";
import { deriveDefaultAuthType } from "./dcp-generator/auth-type.js";
import { isAliasId, parseAliasId, toAliasId } from "./alias.js";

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

const { Pool } = pg;

const POSTGRESQL_DATABASE = process.env.POSTGRESQL_DATABASE || "CorsairDb";

export const pool = new Pool({
  host: process.env.POSTGRESQL_HOST,
  port: Number(process.env.POSTGRESQL_PORT || "5432"),
  database: POSTGRESQL_DATABASE,
  user: process.env.POSTGRESQL_USERNAME,
  password: process.env.POSTGRESQL_PASSWORD,
});

// TODO: When an external caller needs user-scoped auth, configure Corsair's
// permission/approval settings here (permissions.mode, approvalBaseUrl, etc.).
// For now the sidecar is backend-only and private to the deployment network;
// the Workspace API is the authorization boundary.

export type RegisteredPlugin = CorsairPlugin;

/** Mutable registry: lazily loaded plugins and per-credential aliases join it at runtime. */
export const plugins: RegisteredPlugin[] = [];

const loadedPluginIds = new Set<string>();

// --- URL domains (two distinct ones) ---
//
// 1. INTERNAL sidecar URL (CORSAIR_API_BASE_URL, e.g. http://corsair:4006).
//    This is the sidecar's OWN API base. It is used ONLY by the .NET backend
//    (WorkspaceAPIs) for backend-to-backend calls (/api/corsair/invoke,
//    /api/oauth/callback, /connect/link, ...). It is never exposed to the
//    browser and is NOT referenced in this file.
//
// 2. PUBLIC proxy URL (derived from APP_BASE_URL). The sidecar is internal-only,
//    so the browser can never reach it directly. Instead, the Workspace API
//    proxies the OAuth flow under the generic "integration" path:
//      /api/integration/connect        -> sidecar /connect
//      /api/integration/oauth-callback -> sidecar /api/oauth/callback
//    The Workspace API is mounted at /api (UsePathBase) and served on the same
//    public host as the workspace app, so the public base is:
//      https://<APP_BASE_URL>/workspace
//    manual.baseUrl / redirectUri MUST point at these public proxy URLs so the
//    provider redirects the browser to the proxy, which forwards to the sidecar.
const publicWorkspaceBaseUrl = process.env.APP_BASE_URL
  ? `https://${process.env.APP_BASE_URL}/workspace`
  : process.env.WORKSPACE_API_BASE_URL; // local-dev fallback only; browser must reach it

// Explicit override, kept in sync with the backend's CORSAIR_REDIRECT_URI. When
// unset, derive the public callback from APP_BASE_URL so it matches the Workspace
// API proxy route /api/integration/oauth-callback.
const corsairRedirectUri =
  process.env.CORSAIR_REDIRECT_URI ??
  `${publicWorkspaceBaseUrl}/api/integration/oauth-callback`;

/**
 * Built once with the live `plugins` array. The SDK reads that array per
 * request (and keys its per-tenant cache on the plugin ids), so pushing a
 * lazily loaded plugin is visible without rebuilding the root.
 */
export const corsair = createCorsair({
  multiTenancy: true,
  plugins,
  database: pool,
  kek: process.env.CORSAIR_KEK!,
  manual: {
    // Browser-facing OAuth endpoints, proxied by the Workspace API under the
    // generic "integration" path. The browser only ever talks to the public
    // URL; it never sees the internal sidecar or its own API URL.
    baseUrl: `${publicWorkspaceBaseUrl}/api/integration/connect`,
    redirectUri: corsairRedirectUri,
  },
});

let pluginLoadFlights = new Map<string, Promise<void>>();

let registryVersion = 0;
let setupDoneVersion = -1;
let setupFlight: Promise<void> | null = null;

/**
 * Runs one setup pass for everything registered so far. Concurrent callers
 * share the in-flight pass, which covers every plugin pushed before it ends.
 */
async function ensureRegistrySetup(): Promise<void> {
  for (;;) {
    if (!setupFlight && setupDoneVersion === registryVersion) return;
    setupFlight ??= (async () => {
      try {
        await rehydrateAliasPlugins();
        await setupCorsair(corsair, { silent: true });
        setupDoneVersion = registryVersion;
      } finally {
        setupFlight = null;
      }
    })();
    await setupFlight;
  }
}

/** Adds newly loaded plugins to the live registry and provisions their rows. */
async function registerPlugins(
  newPlugins: readonly RegisteredPlugin[],
): Promise<void> {
  const added: RegisteredPlugin[] = [];
  for (const plugin of newPlugins) {
    if (loadedPluginIds.has(plugin.id)) continue;
    plugins.push(plugin);
    registryVersion += 1;
    added.push(plugin);
  }
  if (added.length === 0) return;
  try {
    await ensureRegistrySetup();
  } catch (err) {
    // Leave nothing half-registered, so the next request retries the load.
    for (const plugin of added) {
      const index = plugins.indexOf(plugin);
      if (index >= 0) plugins.splice(index, 1);
    }
    throw err;
  }
  for (const plugin of added) loadedPluginIds.add(plugin.id);
}

/**
 * Imports and registers a plugin's module on first use. First loads of
 * distinct plugins proceed concurrently (one in-flight load per plugin id);
 * concurrent first uses of the same plugin share its flight. Returns false
 * when `pluginId` is not an onboarded plugin.
 */
export async function ensurePluginLoaded(pluginId: string): Promise<boolean> {
  const basePluginId = resolveBasePluginId(pluginId);
  if (!isKnownPlugin(basePluginId)) return false;
  if (loadedPluginIds.has(basePluginId)) {
    if (isAliasId(pluginId)) ensureAliasPlugin(pluginId);
    return true;
  }

  let flight = pluginLoadFlights.get(basePluginId);
  if (!flight) {
    flight = (async () => {
      const startedAt = Date.now();
      try {
        if (!loadedPluginIds.has(basePluginId)) {
          const plugin = (await loadPlugin(basePluginId)) as RegisteredPlugin;
          await registerPlugins([plugin]);
        }
      } finally {
        const elapsedMs = Date.now() - startedAt;
        const budgetMs = 30_000;
        const verdict = elapsedMs <= budgetMs ? "within-budget" : "OVER-BUDGET";
        (elapsedMs <= budgetMs ? console.log : console.warn)(
          `[corsair:cold-start] plugin=${basePluginId} import+provision=${elapsedMs}ms budget=${budgetMs}ms ${verdict}`,
        );
        pluginLoadFlights.delete(basePluginId);
      }
    })();
    pluginLoadFlights.set(basePluginId, flight);
  }
  await flight;
  if (isAliasId(pluginId)) ensureAliasPlugin(pluginId);
  return true;
}

/** Plugin metadata exposed by the Corsair SDK. */
type PluginMeta = {
  id: string;
  name: string;
  oauthConfig?: {
    providerName?: string;
    scopes?: string[];
    authUrl?: string;
    tokenUrl?: string;
  };
  options?: { authType?: string };
  authConfig?: Record<string, unknown>;
};

/** Return every registered plugin that ships an oauthConfig. */
export function getOAuthPlugins(): PluginMeta[] {
  return plugins
    .map((p) => p as unknown as PluginMeta)
    .filter((p) => p.oauthConfig !== undefined);
}

/** Resolves a plugin instance id to the base plugin it overrides. */
export function resolveBasePluginId(pluginId: string): string {
  return parseAliasId(pluginId)?.basePluginId ?? pluginId.trim().toLowerCase();
}

/**
 * Plugin and tenant named by a createLink OAuth state, or undefined when it is
 * unreadable or forged. Verifies the SDK's HMAC signature with the sidecar KEK
 * before trusting the payload, so forged states cannot force a plugin import.
 * Lets a route load the plugin before the SDK verifies the state.
 */
export function parseOAuthState(
  state: string,
): { plugin: string; tenantId: string } | undefined {
  try {
    const kek = process.env.CORSAIR_KEK;
    if (!kek) return undefined;
    const dot = state.lastIndexOf(".");
    if (dot === -1) return undefined;
    const payload = state.slice(0, dot);
    const expected = Buffer.from(
      createHmac("sha256", kek).update(payload).digest("base64url"),
      "base64url",
    );
    const actual = Buffer.from(state.slice(dot + 1), "base64url");
    if (
      actual.length !== expected.length ||
      !timingSafeEqual(actual, expected)
    ) {
      return undefined;
    }
    const decoded = JSON.parse(
      Buffer.from(payload, "base64url").toString("utf8"),
    ) as { plugin?: unknown; tenantId?: unknown };
    return typeof decoded.plugin === "string" &&
      typeof decoded.tenantId === "string"
      ? { plugin: decoded.plugin, tenantId: decoded.tenantId }
      : undefined;
  } catch {
    return undefined;
  }
}

/** True if a registered plugin (or one of its per-credential instances) supports OAuth. */
export function isOAuthPlugin(pluginId: string): boolean {
  const basePluginId = resolveBasePluginId(pluginId);
  return getOAuthPlugins().some((p) => p.id === basePluginId);
}

/** Resolve a plugin instance id to its base plugin metadata, or undefined if unknown. */
export function getPluginMeta(pluginId: string): PluginMeta | undefined {
  const basePluginId = resolveBasePluginId(pluginId);
  return plugins
    .map((p) => p as unknown as PluginMeta)
    .find((p) => p.id === basePluginId);
}

/**
 * True if the plugin's real default auth mode is OAuth 2 and it ships OAuth app
 * settings. Mirrors the catalog generator's default-mode derivation, so the
 * sidecar only treats providers the dialog treats as OAuth as OAuth-capable.
 */
export function isOAuthTwoPlugin(pluginId: string): boolean {
  const meta = getPluginMeta(pluginId);
  if (!meta) return false;
  return deriveDefaultAuthType(meta) === "oauth_2" && meta.oauthConfig !== undefined;
}

/**
 * Registers a per-credential plugin instance (a spread copy of its base plugin
 * under an alias id) so the SDK resolves it to its own integration row.
 * Returns the alias id, or null when the id is malformed or its base plugin is
 * unknown or not OAuth-capable.
 */
export function ensureAliasPlugin(aliasId: string): string | null {
  const parsed = parseAliasId(aliasId);
  if (!parsed) return null;
  if (plugins.some((plugin) => plugin.id === aliasId)) return aliasId;

  const basePlugin = plugins.find((plugin) => plugin.id === parsed.basePluginId);
  if (!basePlugin || basePlugin.oauthConfig === undefined) return null;

  plugins.push({ ...basePlugin, id: aliasId } as RegisteredPlugin);
  return aliasId;
}

/**
 * Picks the registered per-credential instance for a plugin/tenant pair, else
 * the base plugin. OAuth accounts live on the instance row, so invocation must
 * address the same instance the connect flow wrote tokens to.
 */
export function resolveRegisteredPluginId(pluginId: string, tenantId: string): string {
  const normalized = pluginId.trim().toLowerCase();
  if (isAliasId(normalized)) return normalized;
  try {
    const aliasId = toAliasId(normalized, tenantId);
    return plugins.some((plugin) => plugin.id === aliasId) ? aliasId : normalized;
  } catch {
    return normalized;
  }
}

/** Re-registers aliases persisted in the integration table at startup. */
async function rehydrateAliasPlugins(): Promise<void> {
  // IMPORTANT NOTE: alias rows carry a '__' + 32-hex suffix that base plugin
  // names never contain, so the scan reads only alias rows instead of every
  // stored credential row.
  const { rows } = await pool.query<{ name: string }>(
    "SELECT name FROM corsair_integrations WHERE name LIKE '%\\_\\_%' ESCAPE '\\'",
  );
  let registered = 0;
  for (const row of rows) {
    if (!isAliasId(row.name)) continue;
    if (ensureAliasPlugin(row.name)) registered += 1;
  }
  if (registered > 0) {
    console.log(`Registered ${registered} per-credential plugin instance(s).`);
  }
}
