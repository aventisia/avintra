# Code runs

Runs Python for an automation that is running on Avintra servers. Commercial/Enterprise only.

- There is no HTTP endpoint. A run reaches `AutomationCodeRunService` only through `CallerContext.GetCodeRunner()`, which
  `ExecuteFlowStep2Service` sets for its own job and person. Runs on machines do not have it.
- Refused: a run with no workspace user (API-key webhook), a job that is not `Running` (after Stop the flow keeps going, so
  this check is what stops new code), and chat or voice agents.
- While queued, the sandbox answers after a few seconds and this service asks again, so the job status is re-read until
  the code starts.
- A lost reply still writes an audit row, with the code's SHA-256 and no code, because only the sandbox redacts.
- LLM Pipeline's `/automation-code-runs` is publicly reachable, so it also needs the short-lived token signed here
  (audience `automation-code-runs`, bound to the code and the inputs).
- Inputs travel apart from the code as one JSON object (1 MB at most). The audit row keeps their names, never their
  values. The script's `result` comes back apart from what it printed.
- This service writes the code audit row itself, with `JobId` and `AutomationName`. Those rows are outside the per-minute
  and storage limits on chat's audit uploads; they have their own storage cap of `MaxEntriesPerWorkspace`, and at it no
  code runs.
