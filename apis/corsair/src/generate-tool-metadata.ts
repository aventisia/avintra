/**
 * Shared Corsair tool metadata generation.
 *
 * This module generates tool metadata from the Corsair plugin registry.
 * Used by both the config file generator and the tool seeder.
 *
 * Avoids duplication and ensures metadata stays in sync across both paths.
 */
import type { PluginMetadata } from "./dcp-generator/types.js";
import {
  DEFAULT_ICON_MAP,
  toPluginMetadataList,
} from "./dcp-generator/plugin-metadata.js";
import { buildOpenApiSpec } from "./dcp-generator/build-openapi.js";
import { listTools } from "./dcp-generator/tools.js";
import { PLUGIN_DESCRIPTIONS } from "./plugin-descriptions.js";

/** The parts of a generated tool that do not depend on its action schemas. */
export type DcpToolIdentity = {
  id: string;
  pluginId: string;
  name: string;
  description: string;
};

export interface GeneratedToolMetadata extends DcpToolIdentity {
  openApiSpec: string;
}

/** Display name and description for one plugin's seeded tool. */
export function describeTool(meta: PluginMetadata): DcpToolIdentity {
  return {
    id: meta.id,
    pluginId: meta.id,
    name: meta.providerName,
    description: PLUGIN_DESCRIPTIONS[meta.id] ?? `${meta.providerName} connector`,
  };
}

/**
 * Generate tool metadata from registered Corsair plugins.
 *
 * @param plugins Corsair plugin instances
 * @param corsair Corsair instance for schema introspection
 * @param iconMap Optional icon URL map per plugin
 * @returns Array of generated tool metadata
 */
export async function generateToolMetadata(
  plugins: readonly unknown[],
  corsair: unknown,
  iconMap = DEFAULT_ICON_MAP,
): Promise<GeneratedToolMetadata[]> {
  if (!corsair) {
    throw new Error("generateToolMetadata requires a corsair instance to introspect schemas.");
  }

  const pluginMetas = toPluginMetadataList(plugins as any, iconMap);
  const tools = listTools(corsair);
  const generatedTools: GeneratedToolMetadata[] = [];

  for (const meta of pluginMetas) {
    const pluginTools = tools.filter((t) => t.plugin.toLowerCase() === meta.id);
    if (pluginTools.length === 0) {
      console.log(`[corsair:metadata] No tools found for plugin '${meta.id}'; skipping.`);
      continue;
    }

    const openApiActions = pluginTools.map((tool) => {
      const segments = tool.path.split(".");
      const action = segments.length > 2 && segments[1] === "api"
        ? segments.slice(2).join(".")
        : segments.slice(1).join(".");
      const description =
        tool.description ?? meta.actionDescriptions[action] ?? "";
      return { action, description, input: tool.input };
    });

    const openApiSpec = buildOpenApiSpec(meta, openApiActions);

    generatedTools.push({
      ...describeTool(meta),
      openApiSpec: JSON.stringify(openApiSpec),
    });
  }

  return generatedTools;
}
