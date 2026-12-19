# Local Stack

Shared reference for testing a change on the running app: code-level tests start only the services they need with `dekit`, and the browser walk runs on the worktree's own `wt-deploy.sh` slot. `dekit.yaml` lists the services and their commands.

## Ready the stack

**Worktree** (Bruno or Playwright evidence only; never `dekit up`, which starts every service):

1. Name only the services the tests call: a Bruno folder needs its own API (`accounts_apis`, `workspace_apis`, …) and `azurite` where it stores files; Playwright needs the app it drives and the APIs behind it.
2. On a machine set up with `scripts/wt-deploy.sh`, the slot's forwarders hold the worktree's API ports, so `dekit start` of `accounts_apis`, `workspace_apis`, `llmpipeline_apis`, `corsair` or `sandbox_api` fails with `Address already in use`. An API the branch leaves unchanged needs nothing started, since its port already forwards to the baseline; a changed one runs with `scripts/wt-deploy.sh deploy <api>` (`accounts-api`, `workspace-api`, `llmpipeline`, `corsair`, `sandbox-api`), which takes over the same port. The code sandbox (`sandbox-api`, port base+7) has no database and runs sandboxes in the machine's Docker; every slot's llmpipeline calls its own sandbox port, which forwards to the baseline's sandbox, so deploy `sandbox-api` to a slot only when the branch changes `apis/sandbox` or `deploy/docker/sandbox`, since its start removes the baseline's running sandboxes. Without that setup, start the APIs with `dekit` like the other services.
3. Run `dekit start --wait --wait-timeout 5m <service>` for each remaining service. It starts the runner with everything else idle and returns once they are ready; a service that fails is a failed check, so read `dekit screen <service>`.
4. Run the tests, then `dekit down`, even when they failed.

## Browser walk and preview of a worktree

`scripts/wt-deploy.sh` (run inside `wt-<N>`) builds only the services you name and serves them at `https://wt<N>-avintra.aventisia.com`; `/e2e-test` deploys the changed services this way and walks the ACs there. Slot 0, the main checkout on the `main` branch, is the always-on baseline at `https://local-avintra.aventisia.com`; slots 1-50 are the overlays; every service a slot does not override is an idle systemd forwarder to it, so a frontend-only change runs no process. Never `dekit up` in a worktree for this.

- `scripts/wt-deploy.sh deploy workspace` (web apps `accounts` `workspace` `studio`; APIs `accounts-api` `workspace-api` `llmpipeline` `corsair` `sandbox-api`; groups `web` `dotnet` `all`). Builds wait on one lock, so parallel agents queue.
- `scripts/wt-deploy.sh status` shows which slot overrides what; `reset [service...]` returns a slot to the baseline; `logs <service>` reads the unit log. Run without arguments in a terminal, it opens a menu that explains each action and asks for its services; agents and scripts name the command.
- `scripts/wt-live.sh on <app...>` serves `accounts`, `workspace` or `studio` at the same slot URL from a live Vite dev server (hot reload) instead of the build; `off <app...>` returns to the build and stops the server, `status` shows which is which, `all` names the three. Without app names, in a terminal, it opens a menu to pick them. It needs sudo for nginx, so without a password-free sudo ask the user to run it. A live app stays live through `wt-deploy.sh deploy`, `reset` and `setup`; switch it off when done, since the dev server keeps running.
- `scripts/wt-deploy.sh baseline` fast-forwards the main checkout to the latest `origin/main` and rebuilds it; it refuses a checkout with uncommitted or untracked files. First-time machine setup: `scripts/wt-deploy.sh setup`, then `baseline`; after each new `create-worktree.sh <n>`, rerun `setup` (nginx vhost, hosts entry).
- IMPORTANT NOTE: the main checkout is read-only while it is the baseline: every slot runs on its code, so make every change in a worktree. Never `dekit up` there, since the baseline holds the same ports and databases.
- IMPORTANT NOTE: the four APIs share data (sessions, tenants, vault credentials), so a slot's APIs use one set of databases. A branch with no new migration file (under a `Migrations/` folder, or in corsair's `migration.sql` or `migrate.ts`) runs the APIs you deploy on the baseline's databases (the main checkout's `AccountsDb`, `WorkspaceDb` and `CorsairDb`) and the rest forward to the baseline; a branch that adds a migration deploys all four APIs together on the slot's own `WT<N>_*` databases, so the migration never touches the baseline's data. Data from an own-database slot is not visible in other slots.
- IMPORTANT NOTE: every slot's services take the baseline's `APP_BASE_URL` because JWT issuer and audience derive from it; password-reset and SSO links therefore point at `local-avintra`, and the session cookies carry that domain, which each slot's nginx vhost rewrites with `proxy_cookie_domain` (rerun `scripts/wt-deploy.sh setup` after a vhost change).

## Where things are

- Web apps of a worktree slot: `https://wt<N>-avintra.aventisia.com/<app>/`, such as `/workspace/` and `/accounts/login`. Open these, never `http://localhost:<VITE_PORT>`.
- API base URLs and fixture users: `tests/bruno/environments/localhost.bru`.
- Service output after it scrolls away: `local-logs/dekit/<service>.log`.
