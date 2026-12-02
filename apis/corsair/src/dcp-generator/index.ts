/**
 * Corsair → Studio Cloud Connector DCP generator.
 *
 * Builds, for one shard of plugins:
 *   1. Per-action Cloud Connector config JSON files (Studio DCP format)
 *   2. Action-selector metadata for the Corsair mapping
 *   3. Deterministic OpenAPI specs (used to seed ai_Tools, mirroring Camel)
 *
 * A shard is generated in a child process so the full registry never has to be
 * resident in one heap; the parent merges the shard results and writes the
 * global artifacts with writeDcpArtifacts().
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import type {
  ActionSelectorCategory,
  CorsairActionInvocation,
  PluginMetadata,
} from "./types.js";
import { DEFAULT_ICON_MAP, toPluginMetadataList } from "./plugin-metadata.js";
import { buildActionConfig } from "./build-action-config.js";
import {
  buildActionSelectorAction,
  buildCorsairMapping,
  buildPluginCategory,
  cleanCorsairFromGlobalMapping,
  loadExistingMapping,
} from "./build-mapping.js";
import { buildOpenApiSpec } from "./build-openapi.js";
import {
  buildIntegrationCatalog,
  buildVaultCredentialConfigs,
  formSatisfiesDefaultAuthMode,
  isPlatformOwnedVaultCredentialType,
  type CorsairIntegrationCatalogEntry,
} from "./integration-catalog.js";
import { listTools } from "./tools.js";
import { describeTool, type DcpToolIdentity } from "../generate-tool-metadata.js";
import { runPluginShards } from "../plugin-shards.js";

const moduleDir = path.dirname(fileURLToPath(import.meta.url));

/** Everything a plugin shard produces; only the small metadata crosses processes. */
export type DcpShardResult = {
  categories: ActionSelectorCategory[];
  invocations: CorsairActionInvocation[];
  pluginMetas: PluginMetadata[];
  tools: DcpToolIdentity[];
};

export type DcpShardOptions = {
  plugins: readonly unknown[];
  corsair: unknown;
  configRoot: string;
  openApiDir: string;
  iconMap?: Record<string, string>;
};

export type DcpArtifactPaths = {
  /** Absolute path to the Cloud Connectors ConfigFiles root. */
  outputDir: string;
  /** Per-plugin config root; defaults to `<outputDir>/Corsair`. */
  configRoot?: string;
  /** Global Cloud Connector mapping; defaults to `<outputDir>/CloudConnectorActionSelectorMappingFile.json`. */
  globalMappingFile?: string;
  frontendCatalogFile?: string;
  vaultCredentialConfigDir?: string;
  regenerateVaultCredentialConfigs?: boolean;
};

/** Write a JSON file with a trailing newline. */
function writeJson(filePath: string, data: unknown): void {
  fs.mkdirSync(path.dirname(filePath), { recursive: true });
  fs.writeFileSync(filePath, JSON.stringify(data, null, 2) + "\n");
}

function readJsonArray(filePath: string): unknown[] | undefined {
  try {
    const parsed = JSON.parse(fs.readFileSync(filePath, "utf8"));
    return Array.isArray(parsed) ? parsed : undefined;
  } catch {
    // Leave malformed or manually maintained files for explicit review.
    return undefined;
  }
}

/** Generate vault credential forms without clobbering platform-owned forms. */
function writeVaultCredentialConfigs(
  entries: readonly CorsairIntegrationCatalogEntry[],
  configs: ReturnType<typeof buildVaultCredentialConfigs>,
  vaultCredentialConfigDir: string,
  regenerate: boolean,
): void {
  const entryByVaultCredentialType = new Map(
    entries.map((entry) => [entry.vaultCredentialType, entry]),
  );

  for (const config of configs) {
    if (isPlatformOwnedVaultCredentialType(config.vaultCredentialType)) continue;

    const filePath = path.join(vaultCredentialConfigDir, config.vaultCredentialType + ".json");
    if (!fs.existsSync(filePath)) {
      writeJson(filePath, config.fields);
      continue;
    }

    const existing = readJsonArray(filePath);
    if (existing !== undefined && existing.length === 0) {
      writeJson(filePath, config.fields);
      continue;
    }

    if (!regenerate || existing === undefined) continue;

    const entry = entryByVaultCredentialType.get(config.vaultCredentialType);
    if (!entry) continue;
    const inputFieldNames = existing
      .filter((field): field is { direction?: string; name?: string } => Boolean(field) && typeof field === "object")
      .filter((field) => field.direction === "Input" && typeof field.name === "string")
      .map((field) => field.name as string);
    if (!formSatisfiesDefaultAuthMode(entry, inputFieldNames)) {
      writeJson(filePath, config.fields);
    }
  }
}

/**
 * Generate the per-plugin artifacts for one shard and return the metadata the
 * parent needs to build the global artifacts.
 */
export function buildDcpShard(options: DcpShardOptions): DcpShardResult {
  const { plugins, corsair, configRoot, openApiDir, iconMap = DEFAULT_ICON_MAP } = options;

  const pluginMetas = toPluginMetadataList(plugins, iconMap);
  const tools = listTools(corsair);

  const categories: ActionSelectorCategory[] = [];
  const invocations: CorsairActionInvocation[] = [];

  for (const meta of pluginMetas) {
    const pluginTools = tools.filter((t) => t.plugin.toLowerCase() === meta.id);
    if (pluginTools.length === 0) {
      console.log(`[corsair:dcp] No tools found for plugin '${meta.id}'; skipping.`);
      continue;
    }

    const actions: ActionSelectorCategory["actions"] = [];
    const openApiActions: Array<{ action: string; description: string; input: any }> = [];

    for (const tool of pluginTools) {
      // listOperations returns full dotted paths like "github.api.issues.list".
      // The sidecar invoke handler starts at tenant[plugin].api and then walks
      // the remaining segments, so the action we pass to the sidecar must be the
      // path after "<plugin>.api.", e.g. "issues.list". The Studio node name uses
      // the same action without the "api." prefix, e.g. "Corsair/Github/IssuesListConnector".
      const segments = tool.path.split(".");
      const action = segments.length > 2 && segments[1] === "api"
        ? segments.slice(2).join(".")
        : segments.slice(1).join(".");
      const description =
        tool.description ?? meta.actionDescriptions[action] ?? "";

      const { config, invocation } = buildActionConfig(meta, action, description, tool.input, tool.output);
      const actionSegment = config.name.split("/").pop() ?? action;
      const configPath = path.join(configRoot, meta.id.charAt(0).toUpperCase() + meta.id.slice(1), `${actionSegment}.json`);
      writeJson(configPath, config);

      invocations.push(invocation);
      actions.push(buildActionSelectorAction(meta, action, description));
      openApiActions.push({ action, description, input: tool.input });
    }

    categories.push(buildPluginCategory(meta, actions));
    writeJson(
      path.join(openApiDir, `${meta.id}.openapi.json`),
      buildOpenApiSpec(meta, openApiActions),
    );
  }

  return {
    categories,
    invocations,
    pluginMetas,
    tools: pluginMetas.map(describeTool),
  };
}

/** Write the global artifacts from the merged shard results. */
export function writeDcpArtifacts(
  artifacts: Pick<DcpShardResult, "categories" | "invocations" | "pluginMetas">,
  options: DcpArtifactPaths,
): void {
  const { categories, invocations, pluginMetas } = artifacts;
  const {
    outputDir,
    configRoot,
    globalMappingFile,
    frontendCatalogFile: frontendCatalogFileOption,
    vaultCredentialConfigDir: vaultCredentialConfigDirOption,
    regenerateVaultCredentialConfigs = false,
  } = options;

  const configRootResolved = configRoot ?? path.join(outputDir, "Corsair");
  // The dedicated Corsair action-selector mapping is a Corsair artifact. On the
  // server it lives alongside the per-plugin configs in the deploy dir; locally
  // it falls back to the codebase ConfigFiles root.
  const corsairMappingFile = configRoot
    ? path.join(configRoot, "CorsairActionSelectorMappingFile.json")
    : path.join(outputDir, "CorsairActionSelectorMappingFile.json");
  // The global mapping is owned by the Workspace API codebase and lives in the
  // same ConfigFiles folder as the Corsair configs, so cleanup targets that file.
  const globalMappingFileResolved = globalMappingFile
    ?? path.join(outputDir, "CloudConnectorActionSelectorMappingFile.json");
  const actionMapFile = path.join(outputDir, "CorsairActionMap.json");
  const integrationCatalogFile = path.join(outputDir, "CorsairIntegrationCatalog.json");
  const vaultCredentialTypeMapFile = path.join(outputDir, "CorsairVaultCredentialTypeToPluginId.json");
  const frontendCatalogFile = frontendCatalogFileOption ?? path.resolve(
    moduleDir,
    "../../../../clients/web-apps/apps/workspace/src/features/02-configure/vault-credentials/vault-credential-config/constants/corsair-integration-catalog.json",
  );
  const vaultCredentialConfigDir = vaultCredentialConfigDirOption ?? (
    process.env.CORSAIR_VAULT_CREDENTIAL_CONFIG_DIR
      ? path.resolve(process.env.CORSAIR_VAULT_CREDENTIAL_CONFIG_DIR)
      : path.resolve(moduleDir, "../../../../clients/web-apps/apps/workspace/src/features/dynamic-config-panel/constants/config-json")
  );

  // Write the dedicated Corsair action-selector mapping. Studio merges this
  // file at runtime instead of reading Corsair entries from the global Cloud
  // Connector mapping.
  writeJson(corsairMappingFile, buildCorsairMapping(categories));

  // Strip any previously merged Corsair entries from the global mapping so the
  // two files never drift out of sync.
  const existingGlobal = loadExistingMapping(globalMappingFileResolved);
  writeJson(globalMappingFileResolved, cleanCorsairFromGlobalMapping(existingGlobal));

  // Write the backend invocation map. This is the single source of truth for
  // resolving dotted sidecar actions from Studio node names.
  writeJson(actionMapFile, invocations);

  // Write the credential mapping consumed by vault credential and backend integrations.
  const integrationCatalog = buildIntegrationCatalog(pluginMetas);
  writeJson(integrationCatalogFile, integrationCatalog);
  const vaultCredentialTypeToPluginId = Object.fromEntries(
    integrationCatalog.reduce<Map<string, string>>((map, entry) => {
      if (!map.has(entry.vaultCredentialType)) map.set(entry.vaultCredentialType, entry.pluginId);
      return map;
    }, new Map()),
  );
  writeJson(vaultCredentialTypeMapFile, vaultCredentialTypeToPluginId);
  writeJson(frontendCatalogFile, integrationCatalog);
  writeVaultCredentialConfigs(
    integrationCatalog,
    buildVaultCredentialConfigs(integrationCatalog),
    vaultCredentialConfigDir,
    regenerateVaultCredentialConfigs,
  );

  console.log(
    `Generated ${categories.reduce((n, c) => n + c.actions.length, 0)} Corsair action configs across ${categories.length} categories.`,
  );
  console.log(`Configs: ${configRootResolved}`);
  console.log(`Corsair mapping: ${corsairMappingFile}`);
  console.log(`Action map: ${actionMapFile}`);
  console.log(`Integration catalog: ${integrationCatalogFile}`);
  console.log(`OpenAPI specs: ${path.join(configRootResolved, "openapi")}`);
}

/** Generate every Corsair artifact, one plugin shard at a time. */
export async function generateDcpFiles(
  options: DcpArtifactPaths,
): Promise<DcpShardResult> {
  const configRoot = options.configRoot ?? path.join(options.outputDir, "Corsair");
  const shards = await runPluginShards<DcpShardResult>("dcp", {
    configRoot,
    openApiDir: path.join(configRoot, "openapi"),
  });
  const merged: DcpShardResult = {
    categories: shards.flatMap((shard) => shard.categories),
    invocations: shards.flatMap((shard) => shard.invocations),
    pluginMetas: shards.flatMap((shard) => shard.pluginMetas),
    tools: shards.flatMap((shard) => shard.tools),
  };
  writeDcpArtifacts(merged, options);
  return merged;
}
