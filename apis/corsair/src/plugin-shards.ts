/**
 * Runs plugin work in bounded child-process shards.
 *
 * Node never unloads ESM modules, so importing the whole registry leaves ~5 GB
 * resident. A shard imports only its own plugins, writes its result to a temp
 * file, and exits; the parent merges the results under the default heap.
 */
import { spawn } from "node:child_process";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { PLUGIN_IDS } from "./plugins.js";

/** Plugins per child process; small enough to keep each child far below the default heap. */
const SHARD_SIZE = 50;

const workerFile = fileURLToPath(
  new URL(
    import.meta.url.endsWith(".ts")
      ? "./plugin-shard-worker.ts"
      : "./plugin-shard-worker.js",
    import.meta.url,
  ),
);

export type ShardMode = "dcp" | "tools" | "seed";

/** Run `mode` over the registry in shards and return each shard's result. */
export async function runPluginShards<T>(
  mode: ShardMode,
  options: Record<string, unknown> = {},
): Promise<T[]> {
  const tempDir = await fs.mkdtemp(path.join(os.tmpdir(), "corsair-shards-"));
  const results: T[] = [];
  try {
    for (let index = 0; index < PLUGIN_IDS.length; index += SHARD_SIZE) {
      const ids = PLUGIN_IDS.slice(index, index + SHARD_SIZE);
      const outFile = path.join(tempDir, `${mode}-${index}.json`);
      await runShard(mode, ids, outFile, options);
      results.push(JSON.parse(await fs.readFile(outFile, "utf8")) as T);
    }
    return results;
  } finally {
    await fs.rm(tempDir, { recursive: true, force: true });
  }
}

function runShard(
  mode: ShardMode,
  ids: readonly string[],
  outFile: string,
  options: Record<string, unknown>,
): Promise<void> {
  return new Promise((resolve, reject) => {
    const child = spawn(
      process.execPath,
      [
        ...process.execArgv,
        workerFile,
        mode,
        JSON.stringify(ids),
        outFile,
        JSON.stringify(options),
      ],
      { stdio: ["ignore", "inherit", "pipe"] },
    );

    let stderr = "";
    child.stderr.on("data", (chunk) => {
      stderr += chunk;
    });
    child.on("error", reject);
    child.on("exit", (code) => {
      if (code === 0) resolve();
      else
        reject(
          new Error(
            `${mode} shard failed (exit ${code}): ${stderr.trim() || "no stderr"}`,
          ),
        );
    });
  });
}
