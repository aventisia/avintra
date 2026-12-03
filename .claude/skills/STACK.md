# Local Stack

Shared reference for testing a change on the running app, which happens only in the main checkout on `local-main`. `dekit.yaml` lists the services and their commands.

## Ready the stack

**Main checkout, on `local-main`** (the UI walkthrough):

1. Run `dekit ls`; when the stack is down, run `dekit up`.
2. Run `dekit restart <service>` for each service the change does not hot-reload into: `accounts_apis` and `workspace_apis` (`dotnet run`) after any change to what they build from, including `AspNetToolkit`, and any service whose env file or dependencies changed.
3. Done when `dekit screen <service>` shows each restarted service listening. A service that fails to start is a failed check; read its output before going further.

**Worktree** (Bruno or Playwright evidence only; never `dekit up`, which starts every service):

1. Name only the services the tests call: a Bruno folder needs its own API (`accounts_apis`, `workspace_apis`, …) and `azurite` where it stores files; Playwright needs the app it drives and the APIs behind it.
2. Run `dekit start --wait --wait-timeout 5m <service>` for each. It starts the runner with everything else idle and returns once they are ready; a service that fails is a failed check, so read `dekit screen <service>`.
3. Run the tests, then `dekit down`, even when they failed.

## Where things are

- Web apps in the main checkout: through the local reverse proxy at `https://local-avintra.aventisia.com/<app>/`, such as `/workspace/` and `/accounts/login`. Open these, never `http://localhost:<VITE_PORT>`. The ports in `clients/web-apps/apps/<app>/.env` are only what the proxy forwards to.
- API base URLs and fixture users: `tests/bruno/environments/localhost.bru`.
- Service output after it scrolls away: `local-logs/dekit/<service>.log`.
