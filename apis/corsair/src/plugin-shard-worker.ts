/**
 * Child-process entry for one plugin shard.
 *
 * Imports only its slice of the registry, computes the requested result, and
 * writes it to a JSON file before exiting. Node never unloads ESM modules, so
 * running the heavy work here is what keeps the parent under the default heap.
 */
import fs from "node:fs";
import { createCorsair } from "corsair";
import { loadPlugins } from "./plugins.js";
import { buildDcpShard } from "./dcp-generator/index.js";
import { listTools } from "./dcp-generator/tools.js";
import { generateToolMetadata } from "./generate-tool-metadata.js";

const [mode, idsJson, outFile, optionsJson] = process.argv.slice(2);
if (!mode || !idsJson || !outFile) {
  throw new Error(
    "usage: plugin-shard-worker <mode> <ids-json> <out-file> [options-json]",
  );
}

const ids = JSON.parse(idsJson) as string[];
const options = JSON.parse(optionsJson ?? "{}") as {
  configRoot?: string;
  openApiDir?: string;
};

const plugins = (await loadPlugins(ids)) as any[];
const corsair = createCorsair({
  multiTenancy: true,
  plugins,
  database: undefined,
  kek: "0".repeat(64),
});

let result: unknown;
switch (mode) {
  case "dcp":
    if (!options.configRoot || !options.openApiDir) {
      throw new Error("dcp shard requires configRoot and openApiDir");
    }
    result = buildDcpShard({
      plugins,
      corsair,
      configRoot: options.configRoot,
      openApiDir: options.openApiDir,
    });
    break;
  case "tools":
    result = listTools(corsair);
    break;
  case "seed":
    result = await generateToolMetadata(plugins, corsair);
    break;
  default:
    throw new Error(`Unknown shard mode: ${mode}`);
}

fs.writeFileSync(outFile, JSON.stringify(result));
