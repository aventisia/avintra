# Local Stack

Shared reference for skills that test a change on the running app. `dekit.yaml` lists the services and their commands.

## Ready the stack

From the checkout or worktree root:

1. Run `dekit ls`; when the stack is down, run `dekit up`.
2. Run `dekit restart <service>` for each service the change does not hot-reload into: `accounts_apis` and `workspace_apis` (`dotnet run`) after any change to what they build from, including `AspNetToolkit`, and any service whose env file or dependencies changed.
3. Done when `dekit screen <service>` shows each restarted service listening. A service that fails to start is a failed check; read its output before going further.

## Where things are

- Web apps: `http://localhost:<VITE_PORT>` from `clients/web-apps/apps/<app>/.env`.
- API base URLs and fixture users: `tests/bruno/environments/localhost.bru`.
- Service output after it scrolls away: `local-logs/dekit/<service>.log`.
