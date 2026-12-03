---
name: e2e-test
description: "Walk an issue's ACs through the browser on local-main in the main checkout, following local-issues/<n>/e2e-guide.md, then copy the evidence back to the worktree. Use when the user asks to run the UI test for an issue after /merge-local."
argument-hint: "Issue number"
---

# E2E Test

Walk an issue's ACs in the browser on `local-main`, the one place the full stack runs, and bring the evidence back to the worktree that owns the branch. Run it only on the user's explicit request in a primary session.

Read [`../STACK.md`](../STACK.md) and [`../UI-WALK.md`](../UI-WALK.md) first. `STACK.md` readies the stack; `UI-WALK.md` defines the walk, its rules of engagement, and the evidence format.

If any command fails, stop at that step and report the exact error.

## Steps

1. **Check where you are.**
   - `git branch --show-current` must print `local-main` and the current directory must be the main checkout (the first entry of `git worktree list --porcelain`). Otherwise stop: this runs only in the main checkout, never in a worktree, because many worktrees run in parallel and a second stack overloads the machine.
   - `<n>` is the argument; without one, stop and ask for it.
   - `local-issues/<n>/brief.md` and `local-issues/<n>/e2e-guide.md` must exist. A missing folder or guide means `/merge-local` has not carried it across (the branch must be committed and pushed first) or `/implement-issue` wrote no guide: say which and stop.
   - `local-issues/<n>/.worktree` holds the source worktree path. Read it; when it is missing or the path is gone, the evidence cannot be copied back, so say so and continue.

2. **Check the change is merged.** Find the issue's branch: `git branch --list "<n>/*"`, one match required (several: ask which). Require `git merge-base --is-ancestor "<branch>" local-main`; otherwise stop and tell the user to run `/merge-local` in the worktree. Report the branch tip you are testing.

3. **Ready the stack** per the main-checkout section of `STACK.md`, restarting the services the change does not hot-reload into (the guide names them). A service that fails to start is a failed check: read its output and stop.

4. **Walk.** Hand the guide to a fresh subagent on the cheapest model (`general-purpose` with `model: haiku` in Claude Code, a small model in OpenCode), giving it: the issue number, the absolute paths of `local-issues/<n>/e2e-guide.md` and `brief.md`, and `local-issues/<n>/` as the evidence directory, and tell it to follow the guide and `UI-WALK.md` exactly. When it is not signed in, it must stop and report; never let it create an account or guess credentials.

5. **Verify the report.** Do not trust a `PASS` unread: open each screenshot the subagent cites and confirm it shows what the AC expects. Downgrade an unbacked `PASS` to `UNVERIFIED` in `evidence.md`, and re-run the AC when a screenshot contradicts it. Confirm the console and network checks were recorded, and that data it created was removed or listed.

6. **Copy the evidence back.** When `.worktree` named a live path, copy only the results there, never `.worktree` itself and never anything outside `local-issues/<n>/`:

   ```sh
   WT="$(cat local-issues/<n>/.worktree)"
   cp -a local-issues/<n>/evidence.md "$WT/local-issues/<n>/"
   find local-issues/<n> -maxdepth 1 -name 'ui-*.png' -exec cp -a {} "$WT/local-issues/<n>/" \;
   ```

7. **Report.** Per AC `PASS`, `FAIL`, or `UNVERIFIED` with the evidence path (`local-issues/<n>/evidence.md` in both checkouts). For each `FAIL`: the repro and the screenshot. Leave the stack running, since the user will likely re-test after a fix; run `dekit down` only when asked. Then say what comes next:
   - `FAIL`: fix on the worktree branch, commit, push, `/merge-local`, then `/e2e-test <n>` again.
   - All `PASS` (or `UNVERIFIED` with accepted gaps): `/create-pr` from the worktree branch.

## Boundaries

- Never edit source, tests, fixtures, or configuration; never run Git mutations (commit, merge, reset, push); `local-main` is never pushed.
- Writes are limited to `local-issues/<n>/` in the main checkout, the copy back to the worktree's `local-issues/<n>/`, and what the walk itself creates and removes.
- Only the local stack at `https://local-avintra.aventisia.com/<app>/` from this repository, per `UI-WALK.md`; never a `localhost:<port>` URL.
