---
name: implement-issue
argument-hint: "Issue number or URL with an approved brief"
description: "Implement a GitHub issue with an approved brief in one session: plan from the brief, change, review, pentest a Security-route change, validate in the browser, and hand over UI test steps."
---

# Implement an Issue

Take an issue with an approved brief to a reviewed, browser-validated, uncommitted change the user tests by hand, in one session. A **Security** brief adds an independent security pass.

Read [`../GITHUB.md`](../GITHUB.md) and [`../BRIEF.md`](../BRIEF.md) first. `GITHUB.md` governs target resolution and request scoping; `BRIEF.md` defines the brief, its Route, and when it is current.

Every fix loop below (checks, review, security pass, browser walk) stops after two attempts in a row leave the same failure or finding with no progress: report the failure, the attempts, and the evidence, and ask the user how to proceed.

## Steps

1. **Fetch** the issue resolved per `GITHUB.md` and its comments, and save the description to `local-issues/<n>/brief.md`:

   ```bash
   gh api "repos/$REPO/issues/$ID"
   gh api "repos/$REPO/issues/$ID/comments" --paginate
   ```

   On a tool error, report it and stop rather than reconstructing issue contents.

2. **Gate on the brief.** Continue only when the description is a brief and the **Fingerprint** and **Pointers** conditions of Current brief in `BRIEF.md` hold; step 4 checks **Behavior**. Otherwise stop and suggest `/refine-issue <n>`. Note the Route: **Security** (or **Full loop** in an older brief) turns on step 9.

3. **Branch.** Create or reuse the issue branch per [`../BRANCH.md`](../BRANCH.md), skipping the push; the user pushes when ready.

4. **Scout.** Read every path the pointers cite and trace its callers and consumers. Done when every AC maps to the files that deliver it and How it works today matches the code. A mismatch means the brief is stale: stop and suggest `/refine-issue <n>`. When the change reaches a **Security** trigger from the Route rule in `BRIEF.md` that a **Standard** brief missed, tell the user and turn on step 9.

5. **Plan** with the `lean` skill at its default level. Show, per AC, the files to change, the change, and the check that proves it, then continue. A plan item beyond the brief waits for the user's approval, and a design choice the brief leaves open waits for the user's pick among the options, with your recommendation. When the brief leaves several design decisions open that depend on one another, settle them with the `grilling` skill before writing the plan.

6. **Implement** the plan with the smallest change per AC, following the `lean` skill at its default level and the area `AGENTS.md` files. When the change alters a touched feature's boundaries, contracts, or invariants, update its `README.md` in short plain language, adding one only where the area `AGENTS.md` calls for it. Where the area has tests, add a regression test for each fixed defect and see it fail first. Run the brief's Verify with commands and the root `AGENTS.md` build checks for every touched area until they pass. On a failure you cannot explain, reproduce it, isolate the earliest wrong state with one-variable experiments, and fix the cause; never loosen an assertion, add a retry or sleep, or widen error handling to get green.

7. **Review** with the `code-review` skill in a fresh subagent (`general-purpose` in Claude Code, `general` in OpenCode) given the issue number, `local-issues/<n>/brief.md`, and the change: `git diff $(git merge-base HEAD origin/main)` plus the new untracked files. Give it the focus: flag every AC the change misses, every change outside the brief, and any way it lets a caller see or change data outside their tenant, space, or role. Also return the **blast radius**: every app, service, shared package, contract (endpoint, DTO, event, schema, migration, configuration, permission), and stored data the change reaches, with its consumers outside the feature and its expected effect (none, intended, or at risk); and rate **merge safety** `SAFE`, `CONDITIONAL` (name the conditions: deployment order, migration, configuration, an unrun check), or `UNSAFE`.

   Fix the findings whose fix stays inside the brief, and ask the user about a fix that goes beyond the brief or a judgement call, with your recommendation. Rerun the checks and the review once more after fixing; findings left after the second run go into the hand-off. Done when the review is clean or every remaining finding is listed.

8. **Ready the stack** per [`../STACK.md`](../STACK.md) when step 9 runs or an AC needs the browser in step 10. Otherwise skip to step 12 and say why.

9. **Security pass** (**Security** route only). Hand the `pentest` skill to a fresh subagent (`general-purpose` in Claude Code, `general` in OpenCode) with the issue number, `local-issues/<n>/brief.md`, the change's base, and `local-issues/<n>/` as the evidence directory. Confirm each blocking finding yourself before acting on it: rerun its PoC, or follow its traced `path:line`. Fix confirmed blocking findings that stay inside the brief, rerun the step 6 checks and step 8, and run the pass again; ask about anything beyond the brief as in step 7. Done when no confirmed blocking finding remains or each is listed for the hand-off.

10. **Validate in the browser** every AC a person would otherwise check by hand, front end or back end, on the user's running `dekit` stack and logged-in Orca browser. Hand the walk per [`../UI-WALK.md`](../UI-WALK.md) to a fresh subagent on the cheapest model (`general-purpose` with model `haiku` in Claude Code, `general` in OpenCode), given the ACs to walk, the brief, the changed files, and `local-issues/<n>/` as the evidence directory. Read its screenshots before accepting a `PASS`.

    Fix a failure that stays inside the brief, then rerun the step 6 checks, step 8, and the failed walk; ask about anything beyond the brief as in step 7. Done when every such AC is `PASS` with its screenshot embedded in `local-issues/<n>/evidence.md`, or `FAIL` or `UNVERIFIED` with the reason recorded there.

11. **Re-review.** When steps 9 or 10 changed code, run the step 7 review once more on the full change and handle its findings as in step 7.

12. **Hand off**, leaving the change uncommitted:
    - Per AC, UI test steps in the product's vocabulary: where to start, what to do, what to expect. For an AC with no screen, how to observe it, such as a Bruno request in `tests/bruno/`.
    - Checks run with their results, each AC's browser result with its evidence paths, and anything unverified.
    - Review findings fixed, and any left open with why.
    - Blast radius and merge safety from the latest review.
    - For **Security**: the pentest mode, security findings by evidence level and severity, and the report path. When step 4 turned on the security pass for a **Standard** brief, say so, so the user can correct the issue's Route.
    - Next steps once the user's test passes: `/commit`, push, `/create-pr`.
