# Aventisia Avintra — Agent Guide

## Repo facts

- The active .NET backend is `apis/WorcBackend-legacy/`, despite its name; there is no other.
- Branch flow: a work branch starts from `main`, goes by PR to `uat` (deployed to `avuat.aventisia.com`), and after UAT passes the same branch goes by PR to `main` (production, `avweb01.aventisia.com` and `avweb02.aventisia.com`, each deployed by hand with the **Deploy production** GitHub Actions workflow). Nothing merges from `uat` to `main`. When the branch conflicts with `uat`, resolve them on a temporary `<branch>-uat` copy and PR that copy to `uat` instead; a `-uat` branch never targets `main`. Both PRs need an approval: any `developers` team member for `uat`, the `owners` team (`.github/CODEOWNERS`) for `main`.
- The repo and tracker are GitHub (`aventisia/avintra`, driven by `gh`; see `.agents/skills/GITHUB.md`). Every server runs the Docker stack; there is no Jenkins or bare-metal deploy. The Runner App and desktop app downloads are uploaded by hand with their publish scripts, `prod` to both production servers. GitHub Actions run `.github/workflows/docker-images.yml`, which pushes images to Docker Hub on every `uat` and `main` push and deploys `uat`'s to UAT, `deploy-production.yml`, which deploys one production server when started by hand (`deploy/docker/HOSTING.md`), and `cla.yml`, which checks CLA signatures on PRs, so add new team members to its `allowlist`; the only pre-commit hook is the gitleaks secret scan in `scripts/hooks`, which `scripts/initial-setup.sh` enables, and CI runs `scripts/secret-scan.sh` before building. Never bypass a finding with `--no-verify` or `.gitleaksignore`; a false positive takes a `gitleaks:allow` comment on its line.
- Local testing: worktrees implement the issue and gather evidence from code-level checks and Bruno or Playwright tests, starting only the services a test needs (`dekit start <service>`, or `scripts/wt-deploy.sh deploy <api>` for a changed API where the slot's forwarders hold the API ports; see `.agents/skills/STACK.md`) and running `dekit down` afterwards; they never run `dekit up`, because many run in parallel and a full stack overloads the machine. To show a worktree's change in the browser, a worktree runs `scripts/wt-deploy.sh deploy <service...>` for only the services it changed and opens `https://wt<N>-avintra.aventisia.com` (`.agents/skills/STACK.md`); `/e2e-test` does this and walks the issue's `e2e-guide.md` there. Feedback is fixed on the work branch, and `/create-pr` comes from that branch once the ACs pass.
- Main checkout: on a machine set up with `scripts/wt-deploy.sh`, it is the always-on baseline every worktree slot falls back to, served at `https://local-avintra.aventisia.com`. Keep it read-only on the `main` branch (investigation, issue creation, grilling), make every change in a worktree, update it with `scripts/wt-deploy.sh baseline`, and never `dekit up` there.
- Local stack (full, on a machine without that baseline): `dekit up`, then `dekit restart <service>` after a change, `dekit screen <service>` for output, `dekit down` to stop; `dekit.yaml` lists the services. Ports come from each service's env files.
- Env files: `scripts/initial-setup.sh` (or `.ps1`) copies each committed `.env.example` to the gitignored `.env.local` (`.env` for the web apps and `tests/bruno`). For the .NET APIs and llmpipeline (under `ENV=local`), `.env.local` overrides the OS environment, so templates hold no secrets: each key reads `__GENERATED_BY_INITIAL_SETUP__`, which setup fills from an existing env file, the OS environment, or a random value.
- Builds: `dotnet build Avplatform.sln` covers the legacy APIs, shared libs, and RunnerApp (alone: `clients/RunnerApp/RunnerApp.slnx`). Web apps (`clients/web-apps`, npm workspaces + Turborepo) check with `npx turbo run typecheck --filter=<package>` and `npx eslint <changed files>` from the package, formatting only changed files with prettier; `npm run pregit` fails (no root ESLint config) after its prettier pass reformats unrelated files. Corsair (`apis/corsair`) installs with `npm ci --force`; read its `README.md` before changing the Workspace↔Corsair boundary.
- Checks: there is no xUnit/NUnit suite. Web apps and packages with `*.test.ts(x)` files run them with `npx vitest run [files]` from the package (Turborepo has no `test` task, and `workspace` has no `test` script). Otherwise verify with the Bruno collection in `tests/bruno/`, `dotnet run --project shared/ExecutorLibrary.Tests`, or the Windows-only `dotnet run --project tests/NodeLibrary.WindowsInterop.Tests -- <n|A>` (one test or all).
- Desktop and Runner apps take the version of the latest `vX.Y.Z` git tag; `scripts/release-version.sh` (or `.ps1`) writes it into their manifests, and desktop publish scripts run it.
- `local-*` directories are gitignored scratch and context, not source.
- Skills and their shared references live only in `.agents/skills/` (Claude Code only reads `.claude/skills/` natively, so link it if using Claude Code); the repo defines no custom agents. Issue work goes `/refine-issue`, then `/implement-issue` (with a `pentest` pass on a **Security** brief), then `/e2e-test` for the UI test on the worktree's slot, `/commit`, a push, and `/create-pr`.

## Where conventions live

- Backend, including build and EF migration gotchas: `apis/WorcBackend-legacy/AGENTS.md`
- Frontend: `clients/web-apps/AGENTS.md`
- Full setup, Docker commands, custom HTTP headers: `DEVELOPMENT.md`
- Deployment: `deploy/docker/HOSTING.md` for Aventisia's servers and `deploy/docker/SELF-HOSTING.md` for customers are the only deployment guides; a deploy change updates whichever it affects.

## EE file marking

Mark a source file `.ee` when only Commercial/Enterprise paths reach it; shared and Community-visible files keep plain names. Builds still include `.ee` files, so marking never changes behaviour.
- TypeScript/JavaScript: `Name.ee.ts`, `Name.ee.tsx`, `name.ee.js`. C#: `Name.ee.cs`, `partial`-class companions included, with no project edits. Python: `name_ee.py`, since a dot makes a module unimportable.
- Java and Rust (the Tauri shell) keep plain names because their filenames are load-bearing; mark commercial-only Java by package or comment.
- `index.ts` barrels and configuration or tooling files (framework configs, project/solution files, migrations shared by all editions, generated artifacts) keep their names.
- Move a whole commercial method into an `.ee` companion; an inline edition-gate one-liner stays in the shared file.

## Documentation and code style boundaries

- Precise names and decomposition carry the meaning. The only internal comments are `IMPORTANT NOTE:` warnings for external constraints, race conditions, or required hacks.
- Public JSDoc/XML and complex public-type docs stay short; internal functions stay undocumented.

## Lifecycle operations

`commit`, `e2e-test`, `create-issue`, `refine-issue`, `add-comment`, `create-pr`, `merge-pr`, and `close-issue` are user-invoked: run one only in a primary session with explicit authorization for that exact mutation, keeping its confirmations and the repository/login identity.
