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

/**
 * Shard children per wave. Single-CPU hosts stay sequential; larger hosts run
 * a bounded wave so one /tools call or generation cannot fork 17 processes.
 */
const SHARD_CONCURRENCY = Math.max(
  1,
  Math.min(
    4,
    typeof os.availableParallelism === "function"
      ? os.availableParallelism()
      : os.cpus().length,
  ),
);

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
  pluginIds: readonly string[] = PLUGIN_IDS,
): Promise<T[]> {
  console.log(
    `[corsair:shards] mode=${mode} slices=${Math.ceil(pluginIds.length / SHARD_SIZE)} concurrency=${SHARD_CONCURRENCY} cpus=${os.cpus().length}`,
  );
  const tempDir = await fs.mkdtemp(path.join(os.tmpdir(), "corsair-shards-"));
  const results: T[] = [];
  const failedSlices: string[] = [];
  try {
    for (
      let start = 0;
      start < pluginIds.length;
      start += SHARD_SIZE * SHARD_CONCURRENCY
    ) {
      const wave: Promise<{ index: number; value: T }>[] = [];
      for (
        let index = start;
        index < Math.min(start + SHARD_SIZE * SHARD_CONCURRENCY, pluginIds.length);
        index += SHARD_SIZE
      ) {
        const ids = pluginIds.slice(index, index + SHARD_SIZE);
        const outFile = path.join(tempDir, `${mode}-${index}.json`);
        wave.push(
          runShard(mode, ids, outFile, options).then(async () => ({
            index,
            value: JSON.parse(await fs.readFile(outFile, "utf8")) as T,
          })),
        );
      }
      const settled = await Promise.allSettled(wave);
      const fulfilled: { index: number; value: T }[] = [];
      settled.forEach((outcome, position) => {
        const index = start + position * SHARD_SIZE;
        const ids = pluginIds.slice(index, index + SHARD_SIZE);
        if (outcome.status === "fulfilled") fulfilled.push(outcome.value);
        else {
          failedSlices.push(ids.join(","));
          console.warn(
            `[corsair:shards] skipping failed ${mode} slice [${ids.join(",")}]: ${outcome.reason instanceof Error ? outcome.reason.message : String(outcome.reason)}`,
          );
        }
      });
      fulfilled.sort((a, b) => a.index - b.index);
      for (const shard of fulfilled) results.push(shard.value);
    }
    if (failedSlices.length > 0) {
      console.warn(
        `[corsair:shards] ${mode}: ${failedSlices.length} slice(s) skipped, ${results.length} succeeded`,
      );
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
            `${mode} shard [${ids.join(",")}] failed (exit ${code}): ${stderr.trim() || "no stderr"}`,
          ),
        );
    });
  });
}
