#!/usr/bin/env bash
# Runs the sandbox containment checks against a running sandbox-api (UAT after any image or runtime change).
# Usage: SANDBOX_TEST_URL=http://<sandbox-api>:4007 SANDBOX_TEST_TOKEN=<token> tests/sandbox/run-security-checks.sh
# Without them, it finds the compose container `sandbox-api` on this host and reads its address and token.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"

if [[ -z "${SANDBOX_TEST_URL:-}" || -z "${SANDBOX_TEST_TOKEN:-}" ]]; then
  container="$(docker ps --filter label=com.docker.compose.service=sandbox-api --format '{{.Names}}' | head -n1)"
  [[ -n "$container" ]] || { echo "sandbox-api is not running; start it with COMPOSE_PROFILES=sandbox" >&2; exit 2; }
  address="$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' "$container" | awk '{print $1}')"
  export SANDBOX_TEST_URL="http://${address}:4007"
  SANDBOX_TEST_TOKEN="$(docker exec "$container" printenv SANDBOX_API_TOKEN)"
  export SANDBOX_TEST_TOKEN
fi

if [[ -z "${SANDBOX_TEST_DEDICATED_DOCKER:-}" && -z "${SANDBOX_TEST_DOCKER_SOCKET:-}" && -S /run/avintra-sandbox/docker.sock ]]; then
  export SANDBOX_TEST_DEDICATED_DOCKER=1
  export SANDBOX_TEST_DOCKER_SOCKET=/run/avintra-sandbox/docker.sock
fi
if [[ -n "${SANDBOX_TEST_DOCKER_SOCKET:-}" ]]; then
  export SANDBOX_TEST_DEDICATED_DOCKER=1
fi

python3 -m pip install --quiet --user pytest httpx
exec python3 -m pytest -v "$here/test_sandbox_security.py" "$@"
