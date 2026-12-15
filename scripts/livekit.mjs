// Runs the local LiveKit server from deploy/livekit/docker-compose.yml in the foreground, so dekit owns its lifecycle.
// IMPORTANT NOTE: the compose file always publishes one fixed set of host ports, so every checkout and worktree
// shares one server; when another checkout already serves the port, this task waits instead of failing.
import { spawn, spawnSync } from "node:child_process";
import { createConnection } from "node:net";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HTTP_PORT = Number(process.env.LIVEKIT_HTTP_PORT ?? 7880);
const composeFile = join(dirname(fileURLToPath(import.meta.url)), "..", "deploy", "livekit", "docker-compose.yml");

const isPortServed = () =>
  new Promise((resolve) => {
    const socket = createConnection({ host: "127.0.0.1", port: HTTP_PORT });
    socket.once("connect", () => {
      socket.destroy();
      resolve(true);
    });
    socket.once("error", () => resolve(false));
  });

const runtimeIsReady = (runtime) => spawnSync(runtime, ["info"], { stdio: "ignore" }).status === 0;

if (await isPortServed()) {
  console.log(`LiveKit is already serving 127.0.0.1:${HTTP_PORT} for another checkout; using it.`);
  setInterval(() => {}, 1 << 30);
} else {
  const runtime = ["docker", "podman"].find(runtimeIsReady);
  if (!runtime) {
    console.error("LiveKit needs a running container engine: start Docker, or Podman, and restart this service.");
    process.exit(1);
  }
  console.log(`Starting LiveKit with ${runtime} compose on 127.0.0.1:${HTTP_PORT}`);
  const compose = (...args) => spawn(runtime, ["compose", "-f", composeFile, ...args], { stdio: "inherit" });
  const server = compose("up");
  const stop = () => compose("down").on("exit", () => process.exit(0));
  for (const signal of ["SIGINT", "SIGTERM"]) process.on(signal, stop);
  server.on("exit", (code) => process.exit(code ?? 0));
}
