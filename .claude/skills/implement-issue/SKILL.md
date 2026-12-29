---
name: implement-issue
argument-hint: "Issue number or URL with an approved brief"
description: "Implement a GitHub issue with an approved brief in one session: plan from the brief, change, review, pentest a Security-route change statically, and hand over UI test steps for the worktree's slot."
---

# Implement an Issue

Take an issue with an approved brief to a reviewed, code-checked, uncommitted change the user then tests in the browser on the worktree's own `wt-deploy.sh` slot, in one session. A **Security** brief adds an independent security pass.

This runs in a worktree, where the evidence is code-level: typecheck, lint, unit tests, and Bruno or Playwright tests. Those may start only the services they need, per [`../STACK.md`](../STACK.md), and `dekit down` when done; never `dekit up`, and no manual browser walkthrough here, because many worktrees run in parallel and a full stack overloads the machine. The UI walkthrough happens afterwards with `/e2e-test`, which deploys the changed services to this worktree's slot with `scripts/wt-deploy.sh` and walks them at `https://wt<N>-avintra.aventisia.com`.

Read [`../GITHUB.md`](../GITHUB.md) and [`../BRIEF.md`](../BRIEF.md) first. `GITHUB.md` governs target resolution and request scoping; `BRIEF.md` defines the brief, its Route, and when it is current.

Every fix loop below (checks, review, security pass) stops after two attempts in a row leave the same failure or finding with no progress: report the failure, the attempts, and the evidence, and ask the user how to proceed.

## Steps

1. **Fetch** the issue resolved per `GITHUB.md` and its comments, and save the description to `local-issues/<n>/brief.md`:

   ```bash
   gh api "repos/$REPO/issues/$ID"
   gh api "repos/$REPO/issues/$ID/comments" --paginate
   ```

   On a tool error, report it and stop rather than reconstructing issue contents.

2. **Gate on the brief.** Continue only when the description is a brief and the **Fingerprint** and **Pointers** conditions of Current brief in `BRIEF.md` hold; step 4 checks **Behavior**. Otherwise stop and suggest `/refine-issue <n>`. Note the Route: **Security** (or **Full loop** in an older brief) turns on step 8.

3. **Branch.** Create or reuse the issue branch per [`../BRANCH.md`](../BRANCH.md), skipping the push; the user pushes when ready.

4. **Scout.** Read every path the pointers cite and trace its callers and consumers. Done when every AC maps to the files that deliver it and How it works today matches the code. A mismatch means the brief is stale: stop and suggest `/refine-issue <n>`. When the change reaches a **Security** trigger from the Route rule in `BRIEF.md` that a **Standard** brief missed, tell the user and turn on step 8.

5. **Plan** with the `lean` skill at its default level. Show, per AC, the files to change, the change, and the check that proves it, then continue. A plan item beyond the brief waits for the user's approval, and a design choice the brief leaves open waits for the user's pick among the options, with your recommendation. When the brief leaves several design decisions open that depend on one another, settle them with the `grilling` skill before writing the plan.

6. **Implement** the plan with the smallest change per AC, following the `lean` skill at its default level and the area `AGENTS.md` files. When the change alters a touched feature's boundaries, contracts, or invariants, update its `README.md` in short plain language, adding one only where the area `AGENTS.md` calls for it. Where the area has tests, add a regression test for each fixed defect and see it fail first. Run the brief's Verify with commands and the root `AGENTS.md` build checks for every touched area until they pass. On a failure you cannot explain, reproduce it, isolate the earliest wrong state with one-variable experiments, and fix the cause; never loosen an assertion, add a retry or sleep, or widen error handling to get green.

7. **Review** with the `code-review` skill in a fresh subagent (`general-purpose` in Claude Code, `general` in OpenCode) given the issue number, `local-issues/<n>/brief.md`, and the change: `git diff $(git merge-base HEAD origin/main)` (on a [shared branch](../BRANCH.md#shared-branch), `git diff <change base>`) plus the new untracked files. Give it the focus: flag every AC the change misses, every change outside the brief, and any way it lets a caller see or change data outside their tenant, space, or role. Also return the **blast radius**: every app, service, shared package, contract (endpoint, DTO, event, schema, migration, configuration, permission), and stored data the change reaches, with its consumers outside the feature and its expected effect (none, intended, or at risk); and rate **merge safety** `SAFE`, `CONDITIONAL` (name the conditions: deployment order, migration, configuration, an unrun check), or `UNSAFE`.

   Fix the findings whose fix stays inside the brief, and ask the user about a fix that goes beyond the brief or a judgement call, with your recommendation. Rerun the checks and the review once more after fixing; findings left after the second run go into the hand-off. Done when the review is clean or every remaining finding is listed.

8. **Security pass** (**Security** route only). Hand the `pentest` skill to a fresh subagent (`general-purpose` in Claude Code, `general` in OpenCode) with the issue number, `local-issues/<n>/brief.md`, the change's base, and `local-issues/<n>/` as the evidence directory, and tell it to run statically: the worktree has no stack. A live attack waits for the worktree's deployed slot, and only when the user asks. Confirm each blocking finding yourself before acting on it: follow its traced `path:line`. Fix confirmed blocking findings that stay inside the brief, rerun the step 6 checks, and run the pass again; ask about anything beyond the brief as in step 7. Done when no confirmed blocking finding remains or each is listed for the hand-off.

9. **Evidence.** For every AC a Bruno request or a Playwright test can prove, add or run that test (`tests/bruno/`, or `npm run test:e2e` in `clients/web-apps/apps/workspace` or `global-admin`) on the smallest stack that serves it per `STACK.md`, then run `dekit down`. Save the run output and any Playwright screenshots under `local-issues/<n>/` and write `local-issues/<n>/evidence.md`: one section per AC headed by its checklist sentence, with the test, its result, and the artifacts (screenshots embedded as `![](<file>.png)`). An AC with no such test states why and stays for the slot walk. Fix a failure that stays inside the brief and rerun the step 6 checks and the test; ask about anything beyond the brief as in step 7. Done when every testable AC is `PASS` with its artifact, or `FAIL` or `UNVERIFIED` with the reason recorded.

10. **Re-review.** When steps 8 or 9 changed code, run the step 7 review once more on the full change and handle its findings as in step 7.

11. **Hand off**, leaving the change uncommitted:
    - The walk guide, written to `local-issues/<n>/e2e-guide.md` for whoever walks the change on the worktree's slot (you in a later session, another agent, or the user). Keep it to what is specific to this issue and defer the rest to `UI-WALK.md` and `STACK.md`:
      - The issue number, the brief path, and the evidence directory `local-issues/<n>/`.
      - The fixtures to create, with how to attach them.
      - Per AC that no Bruno or Playwright test covers and so is not yet walked: the actor, where to start, what to do in the product's vocabulary, and what to expect; for an AC with no screen, how to observe it, such as a Bruno request in `tests/bruno/`.
      - Behaviours that differ by environment or are expected-absent, and any extra checks the review raised.
      - Keep it free of credentials and tokens.
    - Checks and tests run with their results, each AC's evidence paths, and anything unverified.
    - Review findings fixed, and any left open with why.
    - Blast radius and merge safety from the latest review.
    - For **Security**: the pentest mode, security findings by evidence level and severity, and the report path. When step 4 turned on the security pass for a **Standard** brief, say so, so the user can correct the issue's Route.
    - Next steps: `/e2e-test <n>` from this worktree, which deploys the changed services to its slot and walks the ACs there (fix on this branch and run it again on feedback); once the ACs pass, `/commit`, push, and `/create-pr`.
