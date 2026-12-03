---
name: merge-local
description: "Merge a committed and pushed worktree branch into the local-only local-main branch of the main checkout, creating local-main from main when it is missing and never pushing it. Use when the user asks to merge into local-main so the change can be tested in the browser."
argument-hint: "Optional: branch to merge (default: the current branch)"
---

# Merge into local-main

Bring a finished worktree branch into `local-main`, the one place the change is walked through in the browser. Run it only on the user's explicit request in a primary session.

## The workflow

- Worktrees (`wt-*`) implement the ACs and gather evidence from code-level checks and Bruno or Playwright tests: typecheck, lint, unit tests, anything that works on one package or a few services. They start only the services a test needs, run `dekit down` afterwards, and never run `dekit up` or a manual browser walkthrough; many run in parallel and a full stack overloads the machine's RAM and CPU.
- Once the branch is committed and pushed, this skill merges it into `local-main` in the main checkout. Only that checkout runs `dekit up` and walks the UI (`STACK.md`, `UI-WALK.md`).
- Feedback goes back to the worktree branch: fix, commit, push, run this skill again. When everything works, check the ACs and `/create-pr` from the worktree branch.
- `local-main` is local-only. **Never push it**, never set an upstream on it, never open a PR from it, and never merge it into any other branch. It does not exist on `origin`.

If any git command fails, stop at that step and report the exact error.

## Steps

1. **Resolve the branch and the main checkout.**
   - Branch: the argument, else the current branch. Stop when it is `main`, `uat`, `local-main`, or detached.
   - Main checkout: the first entry of `git worktree list --porcelain`. Call its path `MAIN`; run the later git commands on it as `git -C "$MAIN"`.

2. **Check the branch is ready.** Run `git fetch origin`, then require:
   - A clean tree when the branch is checked out here (`git status --porcelain` prints nothing).
   - The branch exists on `origin` and `git rev-parse "<branch>"` equals `git rev-parse "origin/<branch>"`.

   Otherwise stop and say what is missing: uncommitted changes → `/commit`; unpushed commits or no remote branch → ask the user to authorize the push (`BRANCH.md` step 6). This skill never commits or pushes the branch itself.

3. **Check `MAIN`.** It must be clean (`git -C "$MAIN" status --porcelain` prints nothing) and `local-main` must not be checked out in another worktree. Otherwise stop and name the dirty paths or the worktree.

4. **Find or create `local-main`.**
   - Exists (`git -C "$MAIN" show-ref --verify --quiet refs/heads/local-main`): `git -C "$MAIN" switch local-main` when it is not checked out.
   - Missing: `git -C "$MAIN" switch -c local-main --no-track origin/main`. Plain `git switch -c` or `git checkout -b` can set the upstream to `origin/main`, so use this exact form.
   - Then enforce the local-only rule:
     - `git -C "$MAIN" config branch.local-main.remote` must print nothing. If it prints anything, run `git -C "$MAIN" branch --unset-upstream` and recheck.
     - `git ls-remote --heads origin local-main` must print nothing. If it lists the branch, report it and leave it alone; do not delete it.

5. **Merge** the branch:

   ```sh
   git -C "$MAIN" merge --no-edit "<branch>"
   ```

   On a conflict, run `git -C "$MAIN" merge --abort`, list the conflicting paths, and stop. Do not resolve them in `local-main`: the user decides whether the worktree branch should take `main` or `local-main` changes first. Say so, and leave `local-main` as it was.

6. **Verify.** Run `git -C "$MAIN" status` and `git -C "$MAIN" log --oneline -3`. Done when `local-main` is clean, contains the branch tip (`git -C "$MAIN" merge-base --is-ancestor "<branch>" local-main`), and still has no upstream. Report how far `local-main` is behind `origin/main` (`git -C "$MAIN" rev-list --left-right --count local-main...origin/main`); never reset or rebase it to catch up, and never push it.

7. **Carry the issue folder across.** The issue number `<n>` is the branch name's leading digits (`668/feat/...` → `668`); with none, skip this step. Source: the worktree where the branch is checked out (`git worktree list`), whose `local-issues/<n>/` must exist; otherwise say it has no issue folder and skip.
   - Require `git -C "$MAIN" check-ignore -q "local-issues/<n>"` to succeed, so only gitignored scratch is written; otherwise stop.
   - Copy without deleting anything in `MAIN`, so evidence already there survives a re-merge: `mkdir -p "$MAIN/local-issues/<n>" && cp -a "<source worktree>/local-issues/<n>/." "$MAIN/local-issues/<n>/"`.
   - Record the source: write the worktree's absolute path into `"$MAIN/local-issues/<n>/.worktree"`, one line. `/e2e-test` copies its evidence back there.
   - Never copy anything but that folder, and never into a tracked path.

8. **Hand off.** Report the branch, the `local-main` HEAD, whether `local-main` was created or reused, and whether the issue folder was copied. Then tell the user:
   - In `MAIN`, run `/e2e-test <n>` to walk the ACs: it readies the stack per `STACK.md`, follows `local-issues/<n>/e2e-guide.md`, and copies the evidence back. Without a guide, say so and suggest re-running the hand-off of `/implement-issue`. To test by hand instead: `dekit up` there, then `dekit restart <service>` for anything that does not hot-reload.
   - Run `dekit down` in the worktree if any of its services are still up.
   - Feedback goes back to the worktree branch; when the ACs pass, `/create-pr` from that branch.
