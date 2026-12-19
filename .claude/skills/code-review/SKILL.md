---
name: code-review
argument-hint: "Diff, commit, branch, file, snippet, or GitHub PR (#123 / URL); optional review focus"
description: "Review a change the way the developer paged when it breaks would: correctness, security, behavior under real load, missing tests, speed, needless code, and this repository's structure, naming, and comment rules. Reads the connected code, not only the diff, explains each finding in plain English, and ends in a pass / needs revision / reject verdict. Use for any code review: review this, the last commit, a branch, a GitHub PR number or URL, or is this over-engineered."
---

# Code Review

Review a change like the senior developer who will be paged when it breaks. Order of importance: correct, safe, holds under load, tested, fast, lean, consistent with this repository. Lean still matters: every extra line must be read, tested, and fixed later. Judge engineering decisions, not formatting, unless formatting hurts readability. The review lists findings and changes no code.

## 1. Load the target

Review what the user names; with nothing named, the uncommitted changes, or the last commit when there are none.

- **GitHub PR** (`#123`, `123`, or a PR URL): follow [`github-pr.md`](github-pr.md). The review stays read-only: the PR is never commented on, approved, rejected, or merged. Landing it is `merge-pr`'s job.
- **Branch**: `git diff <base>...HEAD`, with the branch's base (ask when unclear).
- **Commit**: `git show <sha>`.
- **Working tree**: `git diff` plus `git diff --cached`, plus new untracked files.
- **Snippet or file**: review it as given.

Done when you hold the complete changed-file list and diffstat. Name any file you could not read (binary, generated, fetch failure) instead of reviewing it blind.

## 2. Understand the change

- Read the root `AGENTS.md`, the area `AGENTS.md` for each touched area (`apis/WorcBackend-legacy/`, `clients/web-apps/`), and each touched feature's `README.md`. Structure and naming are judged against these.
- Read the diff, then the code it connects to: callers of every changed function, the functions it calls, and the tests.
- Trace the real flow: where data comes in, what is stored, what goes out.
- A change can break code it does not touch. When a signature, return value, DTO, or behavior changes, grep every caller and consumer, the other side of the frontend/backend boundary included.
- Judge scale against the expected load: a multi-tenant service where many users, spaces, and runners act at once. Name any other load you assumed.

## 3. Look for

1. **Bug:** wrong result, crash, missed edge case (empty, zero, last item, rounding, time zones), unhandled exception or promise, resource leak, a caller broken by the change, a fix applied in one caller while the shared function stays broken.
2. **Risk:** security holes (injection, weak randomness, secrets, missing authentication or authorization, unchecked user input, data visible across tenant, space, or role), data loss (swallowed errors, writes in the wrong order, no transaction), breaking changes to APIs, data models, or stored state.
3. **Scale:** fine for one user, wrong for many: check-then-write races, the same work done by every process, memory or lists that only grow, a query per item, O(n²) on big input, per-process state that must be shared.
4. **Missing test:** risky new logic (a branch, a parser, money, security, data writes, a bug fix) with no test that fails when it breaks, in an area that has tests (root `AGENTS.md` → Checks). One good test, not coverage.
5. **Speed:** big slowdowns are problems. Small wins, such as work repeated in a hot loop, are suggestions. On backend changes, check related-data loading against the review checklist item in `apis/WorcBackend-legacy/AGENTS.md`.
6. **Structure:** one responsibility per file, inside the feature-folder layout the area `AGENTS.md` defines; oversized files and logic crammed into one file. A feature carries the same name on the frontend and the backend: the `src/features/<feature>/` folder, its `.apis.ts` and DTO files, and the backend controller, service, and DTOs name the domain identically, differing only in casing. Flag every mismatch (`machines` vs `RunnerController`), naming both sides and the name to converge on.
7. **Comments:** precise names and decomposition carry the meaning; a large function held together by explanatory comments needs splitting. Exported or public APIs and complex public types carry one short JSDoc/XML sentence; internal code stays undocumented. The only inline comments are `IMPORTANT NOTE:` warnings about external constraints, race conditions, or required hacks.
8. **Lean:** code that should not exist or should be smaller.
   - delete: dead code, unused variables, imports, options, or branches, stale scaffolding, speculative features
   - reuse: the repo already has this helper, hook, or service (name the path)
   - stdlib / native: the standard library or platform already does it; a new dependency for a few lines
   - yagni: abstraction with one implementation, configuration nobody sets
   - merge: near-copies that must change together
   - split: one function doing several unrelated jobs, so it is hard to read or test. Split by job, never by line count, and never into helpers that exist only to make a function shorter.

## 4. Check before you report

- Every finding needs a concrete case: "this input or situation leads to this wrong result". No case, no finding. Structure, naming, and comment findings cite the `AGENTS.md` rule they break instead.
- Re-read the lines and confirm: the caller exists, the value can really be empty, the code really is unused.
- A shortcut whose `IMPORTANT NOTE:` comment (or older `shortcut:` comment) names its limit is a decision, not a finding, unless the expected load already crosses it.
- Propose the smallest fix that works. Prefer fixes that delete code. Never add layers, frameworks, or configuration the problem does not need.
- No style taste, no "consider", no vague worries.

## 5. Report

Very simple English: short sentences, everyday words. Explain a technical term the first time you use it. The reader may never have seen this code.

Open with the scope (changed-file list and diffstat), then `What this change does:` in two or three sentences.

Then the findings in three groups, skipping empty ones:

- **Must fix:** bug, security, data loss, breaks at the expected load.
- **Should fix:** risky code without a test, real slowness, duplication, a structure, naming, or comment rule broken, a function that mixes jobs, code that should not exist.
- **Nice to have:** small speed-ups, shorter forms.

Number findings across all groups, so the user can say "fix 2 and 5". Every finding has a title, its `path:line`, and four parts of one or two short sentences each:

```markdown
2. **Orders land on the wrong day** (`billing/close_day.py:L40-52`)
   - **What this is:** At midnight this job closes the day and bills all orders of that day.
   - **Problem:** It takes "today" from the server clock, which runs in UTC. An order placed at 00:30 in Berlin is billed on the day before.
   - **Fix:** Compute the day once in the shop's time zone: `datetime.now(ZoneInfo("Europe/Berlin")).date()`. One line, nothing else changes.
   - **If we skip it:** Late orders show the wrong date, and accounting fixes them by hand.
```

Answer any review focus the caller gave in its own section after the findings.

End with:

- `Verdict:` `pass`, `needs revision` (fix the numbered findings first), or `reject` (the approach is wrong), with a one-line reason. Any Must fix finding rules out `pass`.
- `Lean: -<N> lines possible.` when lean findings exist.
- `Not checked:` one line, when something mattered and you could not check it.

Nothing found: the scope, `What this change does:`, then `Verdict: pass` and one line on what you checked.
