/**
 * Corsair tools seeding script — sidecar-owned artifact seeding.
 *
 * This script seeds Corsair-provided tools into the Workspace database
 * (ai_PlatformTools table) as part of the Corsair deployment pipeline. It uses
 * the shared generateToolMetadata() function to build tool specs directly from
 * the Corsair plugin registry (no file dependency).
 *
 * Rows are identified by a deterministic id derived from the plugin id, so a
 * re-run updates the existing row in place and keeps its id. The stored Name is
 * the product display name; a separate popular-tools.json decides which names
 * are marked IsPopular (a missing or malformed file aborts the pass). IsDisabled
 * is written only on insert, so an operator-disabled row stays disabled across
 * re-runs.
 *
 * Typical usage:
 *   npm run seed:tools
 *
 * Environment variables required:
 *   - POSTGRESQL_HOST, POSTGRESQL_PORT, POSTGRESQL_USERNAME, POSTGRESQL_PASSWORD,
 *     POSTGRESQL_WORKSPACE_DB_NAME (Workspace database connection)
 */
import dotenv from "dotenv";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import pg from "pg";
import crypto from "node:crypto";
// Import the lazy registry indirectly through the shard runner (NOT corsair.js).
// corsair.js eagerly calls createCorsair({ kek: process.env.CORSAIR_KEK! }) at
// module load, which throws CorsairKekMissingError when CORSAIR_KEK is not set
// (e.g. the seed step on the server). The seed only needs plugin metadata, which
// the shard worker builds from a self-contained corsair instance.
import { runPluginShards } from "./plugin-shards.js";
import type { GeneratedToolMetadata } from "./generate-tool-metadata.js";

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

const WORKSPACE_DATABASE =
  process.env.POSTGRESQL_WORKSPACE_DB_NAME || "WorkspaceDb";

// popular-tools.json lives in src/data. The cwd candidate covers
// `npm run seed:tools` from apis/corsair; the module-relative candidate covers
// the compiled dist/ entry point, where the Dockerfile places the same file.
const POPULAR_TOOLS_PATH_CANDIDATES = [
  path.resolve(process.cwd(), "src/data/popular-tools.json"),
  fileURLToPath(new URL("./data/popular-tools.json", import.meta.url)),
];

const workspacePool = new Pool({
  host: process.env.POSTGRESQL_HOST,
  port: Number(process.env.POSTGRESQL_PORT || "5432"),
  database: WORKSPACE_DATABASE,
  user: process.env.POSTGRESQL_USERNAME,
  password: process.env.POSTGRESQL_PASSWORD,
});

/** Generate a deterministic GUID from a seed string (matching .NET's DeterministicGuid). */
function deterministicGuid(seed: string): string {
  const hash = crypto.createHash("md5").update(seed, "utf8").digest();

  // Set version to 4 (random) and variant bits per RFC 4122.
  hash[6] = (hash[6] & 0x0f) | 0x40;
  hash[8] = (hash[8] & 0x3f) | 0x80;

  const hex = hash.toString("hex");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

/** Convert a plugin id (e.g. "googlecalendar") to PascalCase ("GoogleCalendar"). */
function toPascalCase(value: string): string {
  return value
    .split(/[^a-zA-Z0-9]+/)
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join("");
}

function warn(message: string): void {
  console.warn(`[corsair:seed] ${message}`);
}

/**
 * Read the configured popular names. A missing or malformed file aborts the pass:
 * continuing would silently clear every existing popular mark on the next update.
 */
function loadPopularToolNames(): string[] {
  const popularFilePath = POPULAR_TOOLS_PATH_CANDIDATES.find((candidate) =>
    fs.existsSync(candidate),
  );
  if (!popularFilePath) {
    throw new Error(
      `Popular tools file not found (${POPULAR_TOOLS_PATH_CANDIDATES.join(", ")}).`,
    );
  }

  let parsed: { popularTools?: unknown };
  try {
    parsed = JSON.parse(fs.readFileSync(popularFilePath, "utf8")) as {
      popularTools?: unknown;
    };
  } catch (err) {
    throw new Error(
      `Popular tools file ${popularFilePath} could not be read or parsed (${(err as Error).message}).`,
    );
  }

  if (!Array.isArray(parsed.popularTools)) {
    throw new Error(
      `Popular tools file ${popularFilePath} has no popularTools list.`,
    );
  }

  return parsed.popularTools
    .map((entry) => {
      const name = (entry as { name?: unknown } | null | undefined)?.name;
      if (typeof name !== "string" || name.trim().length === 0) {
        warn(
          `Ignoring popular-tools entry without a non-empty name: ${JSON.stringify(entry)}.`,
        );
        return "";
      }
      return name.trim();
    })
    .filter((name) => name.length > 0);
}

/**
 * Resolve the popular subset with warning-only validation. A duplicated list
 * entry, an unmatched name, an ambiguous name, or a display name shared by more
 * than one catalog entry warns and continues; ambiguous names are not marked.
 */
function resolvePopularToolNames(
  generatedTools: GeneratedToolMetadata[],
  popularNames: string[],
): Set<string> {
  const catalogNames = new Map<
    string,
    { displayName: string; pluginId: string }[]
  >();
  for (const tool of generatedTools) {
    const displayName = tool.name.trim();
    const key = displayName.toLowerCase();
    catalogNames.set(key, [
      ...(catalogNames.get(key) ?? []),
      { displayName, pluginId: tool.pluginId },
    ]);
  }

  for (const names of catalogNames.values()) {
    if (names.length > 1) {
      warn(
        `Catalog display name '${names[0].displayName}' is shared by ${names.length} providers (${names.map((entry) => entry.pluginId).join(", ")}); seeding them not popular.`,
      );
    }
  }

  const popularNameCounts = new Map<
    string,
    { displayName: string; count: number }
  >();
  for (const popularName of popularNames) {
    const key = popularName.toLowerCase();
    const existing = popularNameCounts.get(key);
    popularNameCounts.set(key, {
      displayName: existing?.displayName ?? popularName,
      count: (existing?.count ?? 0) + 1,
    });
  }

  const popularKeys = new Set<string>();
  for (const [key, { displayName, count }] of popularNameCounts) {
    if (count > 1) {
      warn(
        `Popular tool '${displayName}' is listed ${count} times; marking it once.`,
      );
    }

    const matches = catalogNames.get(key) ?? [];
    if (matches.length === 0) {
      warn(`Popular tool '${displayName}' matches no catalog entry.`);
      continue;
    }
    if (matches.length > 1) {
      warn(
        `Popular tool '${displayName}' matches ${matches.length} catalog entries (${matches.join(", ")}); leaving it not popular.`,
      );
      continue;
    }

    popularKeys.add(key);
  }

  return popularKeys;
}

/** Seed Corsair tools generated from the plugin registry into ai_PlatformTools. */
async function seedCorsairTools(): Promise<void> {
  // A failing connection must fail the command, not be reported per tool.
  await workspacePool.query("SELECT 1");

  console.log(
    "[corsair:seed] Generating tool metadata from plugin registry...",
  );
  const generatedTools = (
    await runPluginShards<GeneratedToolMetadata[]>("seed")
  ).flat();

  if (generatedTools.length === 0) {
    throw new Error(
      "No Corsair tools were generated from the plugin registry.",
    );
  }

  const popularToolNames = loadPopularToolNames();
  const popularKeys = resolvePopularToolNames(generatedTools, popularToolNames);

  type SeedRow = {
    toolId: string;
    toolName: string;
    description: string;
    openApiSpec: string;
    parsedSchema: string;
    isPopular: boolean;
    pluginId: string;
  };
  const rows: SeedRow[] = [];
  const claimedNames = new Map<string, string>();
  const failedPlugins: string[] = [];

  for (const tool of generatedTools) {
    const toolName = tool.name.trim();
    if (!toolName) {
      warn(`Skipping plugin '${tool.pluginId}': it has no display name.`);
      continue;
    }
    // IMPORTANT NOTE: ai_PlatformTools has a unique index on Name; a catalog
    // duplicate warns (naming both providers) and the later row is skipped.
    const claimedNameKey = toolName.toLowerCase();
    const claimant = claimedNames.get(claimedNameKey);
    if (claimant !== undefined) {
      warn(
        `Skipping plugin '${tool.pluginId}': display name '${toolName}' is already claimed by plugin '${claimant}'.`,
      );
      continue;
    }
    claimedNames.set(claimedNameKey, tool.pluginId);

    let parsedSchema: string;
    try {
      parsedSchema = JSON.stringify(JSON.parse(tool.openApiSpec));
    } catch (err) {
      failedPlugins.push(tool.pluginId);
      warn(
        `Failed to seed plugin '${tool.pluginId}': invalid OpenAPI spec (${(err as Error).message}).`,
      );
      continue;
    }

    rows.push({
      toolId: deterministicGuid(`corsair-tool-${toPascalCase(tool.id)}`),
      toolName,
      description: tool.description,
      openApiSpec: tool.openApiSpec,
      parsedSchema,
      isPopular: popularKeys.has(claimedNameKey),
      pluginId: tool.pluginId,
    });
  }

  if (rows.length === 0) {
    throw new Error(
      "No Corsair tools were seeded; check the Workspace database connection and columns.",
    );
  }

  // Batched existence + name-conflict probes: two round-trips for the whole
  // registry instead of thousands of sequential per-tool SELECTs.
  const toolIds = rows.map((row) => row.toolId);
  const existingResult = await workspacePool.query<{ Id: string }>(
    `SELECT "Id" FROM "ai_PlatformTools" WHERE "Id" = ANY($1)`,
    [toolIds],
  );
  const existingIds = new Set(existingResult.rows.map((row) => row.Id));

  const toolNames = [...new Set(rows.map((row) => row.toolName))];
  const nameHolderResult = await workspacePool.query<{
    Id: string;
    Name: string;
  }>(`SELECT "Id", "Name" FROM "ai_PlatformTools" WHERE "Name" = ANY($1)`, [
    toolNames,
  ]);
  const nameHolderByName = new Map(
    nameHolderResult.rows.map((row) => [row.Name, row.Id]),
  );

  const inserts: SeedRow[] = [];
  const updates: SeedRow[] = [];
  for (const row of rows) {
    // IMPORTANT NOTE: a stale row already holding this name under a different id must be
    // reconciled by an operator; the row is skipped and named so the pass can report it.
    const holderId = nameHolderByName.get(row.toolName);
    if (holderId !== undefined && holderId !== row.toolId) {
      failedPlugins.push(row.pluginId);
      warn(
        `Failed to seed plugin '${row.pluginId}': display name '${row.toolName}' is already held by row ${holderId}.`,
      );
      continue;
    }
    (existingIds.has(row.toolId) ? updates : inserts).push(row);
  }

  const CHUNK_SIZE = 500;
  for (let start = 0; start < inserts.length; start += CHUNK_SIZE) {
    const chunk = inserts.slice(start, start + CHUNK_SIZE);
    const values: string[] = [];
    const params: unknown[] = [];
    chunk.forEach((row, index) => {
      const base = index * 6;
      values.push(
        `($${base + 1}, $${base + 2}, $${base + 3}, $${base + 4}, $${base + 5}::jsonb, $${base + 6})`,
      );
      params.push(
        row.toolId,
        row.toolName,
        row.description,
        row.openApiSpec,
        row.parsedSchema,
        row.isPopular,
      );
    });
    await workspacePool.query(
      `INSERT INTO "ai_PlatformTools" ("Id", "Name", "Description", "OpenApiSpec", "ParsedSchema", "IsPopular", "IsDisabled")
       VALUES ${values.join(", ")}`,
      params,
    );
  }

  for (let start = 0; start < updates.length; start += CHUNK_SIZE) {
    const chunk = updates.slice(start, start + CHUNK_SIZE);
    const values: string[] = [];
    const params: unknown[] = [];
    chunk.forEach((row, index) => {
      const base = index * 6;
      values.push(
        `($${base + 1}, $${base + 2}, $${base + 3}, $${base + 4}, $${base + 5}::jsonb, $${base + 6})`,
      );
      params.push(
        row.toolId,
        row.toolName,
        row.description,
        row.openApiSpec,
        row.parsedSchema,
        row.isPopular,
      );
    });
    await workspacePool.query(
      `UPDATE "ai_PlatformTools" AS tool SET
         "Name" = patch."Name",
         "Description" = patch."Description",
         "OpenApiSpec" = patch."OpenApiSpec",
         "ParsedSchema" = patch."ParsedSchema",
         "IsPopular" = patch."IsPopular"
       FROM (VALUES ${values.join(", ")}) AS patch("Id", "Name", "Description", "OpenApiSpec", "ParsedSchema", "IsPopular")
       WHERE tool."Id" = patch."Id"`,
      params,
    );
  }

  const seedCount = inserts.length + updates.length;
  const popularCount = rows.filter(
    (row) => row.isPopular && !failedPlugins.includes(row.pluginId),
  ).length;

  if (seedCount === 0) {
    throw new Error(
      "No Corsair tools were seeded; check the Workspace database connection and columns.",
    );
  }

  if (failedPlugins.length > 0) {
    throw new Error(
      `Failed to seed ${failedPlugins.length} plugin(s): ${failedPlugins.join(", ")}.`,
    );
  }

  console.log(
    `[corsair:seed] Seeded ${seedCount} Corsair tools (${popularCount} popular) into ai_PlatformTools.`,
  );
}

async function main() {
  try {
    console.log("[corsair:seed] Seeding Corsair tools...");
    await seedCorsairTools();

    console.log("[corsair:seed] Corsair tools seeding complete.");
  } catch (err) {
    console.error("[corsair:seed] Seeding failed:", err);
    process.exit(1);
  } finally {
    await workspacePool.end();
  }
}

main();
