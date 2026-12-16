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

## Preview a worktree in the browser

`scripts/wt-deploy.sh` (run inside `wt-<N>`) builds only the services you name and serves them at `https://wt<N>-avintra.aventisia.com`. Slot 1 (`wt-1`, a worktree of `origin/main`) is the always-on baseline; slots 2-50 are the overlays; every service a slot does not override is an idle systemd forwarder to it, so a frontend-only change runs no process. Never `dekit up` in a worktree for this.

- `scripts/wt-deploy.sh deploy workspace` (web apps `accounts` `workspace` `studio`; APIs `accounts-api` `workspace-api` `llmpipeline` `corsair`; groups `web` `dotnet` `all`). Builds wait on one lock, so parallel agents queue.
- `scripts/wt-deploy.sh status` shows which slot overrides what; `reset [service...]` returns a slot to the baseline; `logs <service>` reads the unit log.
- `scripts/wt-deploy.sh baseline` moves slot 1 to the latest `origin/main`. First-time machine setup: `scripts/wt-deploy.sh setup`, then `scripts/create-worktree.sh 1`, then `baseline`; after each new `create-worktree.sh <n>`, rerun `setup` (nginx vhost, hosts entry).
- IMPORTANT NOTE: the four APIs share data (sessions, tenants, vault credentials), so a slot's APIs use one set of databases. A branch with no new migration file (under a `Migrations/` folder, or in corsair's `migration.sql` or `migrate.ts`) runs the APIs you deploy on the baseline's `WT1_*` databases and the rest forward to the baseline; a branch that adds a migration deploys all four APIs together on the slot's own `WT<N>_*` databases, so the migration never touches the baseline's data. Data from an own-database slot is not visible in other slots.
- IMPORTANT NOTE: every slot's services take the baseline's `APP_BASE_URL` because JWT issuer and audience derive from it; password-reset and SSO links therefore point at `wt1-avintra`, and the session cookies carry that domain, which each slot's nginx vhost rewrites with `proxy_cookie_domain` (rerun `scripts/wt-deploy.sh setup` after a vhost change).

## Where things are

- Web apps in the main checkout: through the local reverse proxy at `https://local-avintra.aventisia.com/<app>/`, such as `/workspace/` and `/accounts/login`. Open these, never `http://localhost:<VITE_PORT>`. The ports in `clients/web-apps/apps/<app>/.env` are only what the proxy forwards to.
- API base URLs and fixture users: `tests/bruno/environments/localhost.bru`.
- Service output after it scrolls away: `local-logs/dekit/<service>.log`.
