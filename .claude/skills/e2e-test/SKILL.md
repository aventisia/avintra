---
name: e2e-test
description: "Deploy the current worktree's changed services with scripts/wt-deploy.sh, then walk an issue's ACs through the browser at the worktree's own URL (https://wt<N>-avintra.aventisia.com), following local-issues/<n>/e2e-guide.md. Use when the user asks to run the UI test for an issue from its worktree."
argument-hint: "Issue number"
---

# E2E Test

Deploy the worktree's change to its own slot, then walk the issue's ACs in the browser at that slot's URL. Run it only on the user's explicit request in a primary session, from the worktree that owns the issue's branch.

Read [`../STACK.md`](../STACK.md) and [`../UI-WALK.md`](../UI-WALK.md) first. `STACK.md` covers `wt-deploy.sh`; `UI-WALK.md` defines the walk, its rules of engagement, and the evidence format.

If any command fails, stop at that step and report the exact error.

## Steps

1. **Check where you are.**
   - The repository root must be a worktree named `wt-<N>` with `<N>` from 1 to 50; the main checkout is the shared baseline and is never deployed to. Otherwise stop. Call `<N>` the slot.
   - `<n>` is the argument; without one, stop and ask for it. `git branch --show-current` must match `<n>/*` or be a [shared branch](../BRANCH.md#shared-branch); otherwise stop and name the mismatch.
   - `local-issues/<n>/brief.md` and `local-issues/<n>/e2e-guide.md` must exist in this worktree. A missing guide means `/implement-issue` wrote none: say so and stop.

2. **Pick the services to deploy.** List what the branch changes, committed or not: `git diff --name-only "$(git merge-base origin/main HEAD)"` plus `git ls-files --others --exclude-standard`. Map each path to the `wt-deploy.sh` services below, and union them. Ignore paths outside the table (docs, tests, skills, scripts).

   | Changed path | Service |
   |---|---|
   | `clients/web-apps/apps/accounts/` | `accounts` |
   | `clients/web-apps/apps/workspace/` | `workspace` |
   | `clients/web-apps/apps/studio/` | `studio` |
   | `clients/web-apps/packages/` | `web` (the three web apps) |
   | `apis/WorcBackend-legacy/AccountsAPIs/` | `accounts-api` |
   | `apis/WorcBackend-legacy/WorkspaceAPIs/` | `workspace-api` |
   | `apis/WorcBackend-legacy/AspNetToolkit/`, `shared/` | `dotnet` (both .NET APIs) |
   | `apis/llmpipeline/` | `llmpipeline` |
   | `apis/corsair/` | `corsair` |
   | `apis/sandbox/`, `deploy/docker/sandbox/` | `sandbox-api` |

   When the list is empty, no service needs deploying: say so, check `scripts/wt-deploy.sh status` and continue to the walk. Show the user the list before deploying.

3. **Deploy.** Run `scripts/wt-deploy.sh deploy <service...>` from the worktree and wait for it to finish; builds queue on one lock, so another worktree's build may hold it. A branch that adds a migration deploys all four APIs on the slot's own `WT<N>_*` databases, so say that in the report. Run `scripts/wt-deploy.sh status` and confirm every deployed service shows as running for this slot; a service that fails is a failed check, so read `scripts/wt-deploy.sh logs <service>` and stop. When `status` says the slot serves an app from its live dev server, the walk would not test the build: ask the user to run `scripts/wt-live.sh off <app>` first. Never `dekit up`.

4. **Walk.** Hand the guide to a fresh subagent on the cheapest model (`general-purpose` with `model: haiku` in Claude Code, a small model in OpenCode), giving it: the issue number, the base URL `https://wt<N>-avintra.aventisia.com`, the absolute paths of `local-issues/<n>/e2e-guide.md` and `brief.md`, and `local-issues/<n>/` as the evidence directory, and tell it to follow the guide and `UI-WALK.md` exactly. When the slot URL is not signed in, it signs in on the slot's `/accounts/login` page with `MY_EMAIL` and `MY_PWD` read from `tests/bruno/.env` in this worktree, typing them into the form without echoing them in command output, reports, or evidence files. When the file or either key is missing or empty, or the sign-in fails, it must stop and report; never let it create an account or guess other credentials.

5. **Verify the report.** Do not trust a `PASS` unread: open each screenshot the subagent cites and confirm it shows what the AC expects. Downgrade an unbacked `PASS` to `UNVERIFIED` in `evidence.md`, and re-run the AC when a screenshot contradicts it. Confirm the console and network checks were recorded, and that data it created was removed or listed.

6. **Report.** Per AC `PASS`, `FAIL`, or `UNVERIFIED` with the evidence path (`local-issues/<n>/evidence.md`), the URL walked, and the services deployed. For each `FAIL`: the repro and the screenshot. Leave the slot deployed, since the user will likely re-test after a fix; run `scripts/wt-deploy.sh reset` only when asked. Then say what comes next:
   - `FAIL`: fix on this branch, then `/e2e-test <n>` again (it redeploys the changed services).
   - All `PASS` (or `UNVERIFIED` with accepted gaps): `/commit` and push if not yet done, then `/create-pr`.

## Boundaries

- Never edit source, tests, fixtures, or configuration; never run Git mutations (commit, merge, reset, push). The only mutation outside the evidence files is `scripts/wt-deploy.sh deploy` for this worktree's own slot.
- Writes are limited to `local-issues/<n>/` in this worktree, the slot's deployed build, and what the walk itself creates and removes.
- Only this worktree's URL, `https://wt<N>-avintra.aventisia.com/<app>/`, per `UI-WALK.md`; never another slot's URL, `localhost:<port>`, or a deployed environment.
