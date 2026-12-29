# Issue Branch

Shared reference for skills that start work on a GitHub issue. Creates or reuses the issue's branch from `origin/main`; the branch later goes by PR to `uat`, then to `main` (see the branch flow in root `AGENTS.md`).

## Steps

1. **Check the tree.** It must be clean; a dirty tree is acceptable only when HEAD is already the issue branch, or a shared branch whose changes are this issue's.
2. **Name** the branch `<issue>/<type>/<slug>`, always starting with the issue number (`490/fix/…`, `482/feat/…`); work with no issue uses `<type>/<slug>`.
   - Type from the issue title prefix: `[Bug]`→`fix`, `[Feature]`/`[Enhancement]`→`feat`, `[Documentation]`→`docs`, `[Security]`→`security`, `[Testing]`→`test`. Ask the user for any other prefix.
   - Slug: the title without its prefix, kebab-cased, cut on a word boundary at 8 words or 60 characters.
3. **Find an existing branch.** When HEAD is a shared branch, follow [Shared branch](#shared-branch) first. Run `git fetch origin` and require `origin/main`. Search for the issue's branch whatever its type or slug, locally with `git branch --list '<issue>/*' '*/<issue>-*'` and remotely with `git ls-remote --heads origin '<issue>/*' '*/<issue>-*'` (`*/<slug>` for work with no issue). The `*/<issue>-*` pattern finds branches made under the older `<type>/<issue>-<slug>` scheme. Drop names ending in `-uat`: they are temporary UAT conflict copies, never the issue branch. One match → Reuse; none → Create; more than one → stop and name them.
4. **Reuse.** Run `git switch "<branch>"` when it exists locally, otherwise `git switch -c "<branch>" --track "origin/<branch>"`. A branch checked out in another worktree stops the work; name that worktree. When the remote branch exists and `@{u}` prints anything other than `origin/<branch>`, run `git branch --set-upstream-to="origin/<branch>"` and recheck. Record ahead/behind counts from `git rev-list --left-right --count HEAD...@{u}`; report a branch behind or diverged from its upstream and never pull, reset, or rebase it. With no remote branch, skip the upstream check and the ahead/behind counts, and record the upstream as none.
5. **Create.** Run `git switch -c "<branch>" --no-track origin/main`, then confirm `git rev-parse --abbrev-ref --symbolic-full-name '@{u}'` fails. If it prints a ref, run `git branch --unset-upstream` and recheck. Plain `git checkout -b` or `git switch -c <branch> <start-point>` can set the upstream to `origin/main`, so use this exact form.
6. **Push**, only when the calling skill or the user authorizes it: `git push -u origin "<branch>":"<branch>"`, then confirm `@{u}` prints `origin/<branch>`. Any other upstream, `origin/main` above all, is a failure to fix. A failed push leaves the local branch in place.
7. **Record** the branch, whether it was created or reused, its base (`git merge-base HEAD origin/main`), HEAD, and upstream.

## Shared branch

One `<type>/<slug>` branch, with no issue number, may carry several related issues, such as `feat/build-automations-from-home-chat`. When HEAD is such a branch (not `main`, `uat`, or a `-uat` copy), ask whether the issue goes on it, unless the user already said so. When it does:

- Stay on it and create no branch: run step 4's upstream checks on it, then steps 6 and 7. When step 3's search finds a branch of the issue's own, name both and ask which to use.
- Commit one issue's work, with `#<issue>` in each subject, before starting the next.
- The issue's **change base** is the parent of its oldest commit on the branch, the first line of `git log --reverse --format=%h -E --grep='#<issue>([^0-9]|$)' origin/main..HEAD`, or `HEAD` when it has none. Where a skill takes one issue's change from `git merge-base HEAD origin/main`, use the change base.
- A PR from the branch carries every issue on it. To release one issue alone, or to make its `-uat` copy, cherry-pick that issue's commits onto a new branch.
