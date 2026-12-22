# Issue Branch

Shared reference for skills that start work on a GitHub issue. Creates or reuses the issue's branch from `origin/main`; the branch later goes by PR to `uat`, then to `main` (see the branch flow in root `AGENTS.md`).

## Steps

1. **Check the tree.** It must be clean; a dirty tree is acceptable only when HEAD is already the issue branch.
2. **Name** the branch `<issue>/<type>/<slug>`, always starting with the issue number (`490/fix/…`, `482/feat/…`); work with no issue uses `<type>/<slug>`.
   - Type from the issue title prefix: `[Bug]`→`fix`, `[Feature]`/`[Enhancement]`→`feat`, `[Documentation]`→`docs`, `[Security]`→`security`, `[Testing]`→`test`. Ask the user for any other prefix.
   - Slug: the title without its prefix, kebab-cased, cut on a word boundary at 8 words or 60 characters.
3. **Find an existing branch.** Run `git fetch origin` and require `origin/main`. Search for the issue's branch whatever its type or slug, locally with `git branch --list '<issue>/*' '*/<issue>-*'` and remotely with `git ls-remote --heads origin '<issue>/*' '*/<issue>-*'` (`*/<slug>` for work with no issue). The `*/<issue>-*` pattern finds branches made under the older `<type>/<issue>-<slug>` scheme. Drop names ending in `-uat`: they are temporary UAT conflict copies, never the issue branch. One match → Reuse; none → Create; more than one → stop and name them.
4. **Reuse.** Run `git switch "<branch>"` when it exists locally, otherwise `git switch -c "<branch>" --track "origin/<branch>"`. A branch checked out in another worktree stops the work; name that worktree. When the remote branch exists and `@{u}` prints anything other than `origin/<branch>`, run `git branch --set-upstream-to="origin/<branch>"` and recheck. Record ahead/behind counts from `git rev-list --left-right --count HEAD...@{u}`; report a branch behind or diverged from its upstream and never pull, reset, or rebase it. With no remote branch, skip the upstream check and the ahead/behind counts, and record the upstream as none.
5. **Create.** Run `git switch -c "<branch>" --no-track origin/main`, then confirm `git rev-parse --abbrev-ref --symbolic-full-name '@{u}'` fails. If it prints a ref, run `git branch --unset-upstream` and recheck. Plain `git checkout -b` or `git switch -c <branch> <start-point>` can set the upstream to `origin/main`, so use this exact form.
6. **Push**, only when the calling skill or the user authorizes it: `git push -u origin "<branch>":"<branch>"`, then confirm `@{u}` prints `origin/<branch>`. Any other upstream, `origin/main` above all, is a failure to fix. A failed push leaves the local branch in place.
7. **Record** the branch, whether it was created or reused, its base (`git merge-base HEAD origin/main`), HEAD, and upstream.
