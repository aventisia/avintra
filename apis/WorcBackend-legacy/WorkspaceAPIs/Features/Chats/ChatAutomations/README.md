# Chat automations

A saved script plus the connector reads that feed it, so Home chat files can be rebuilt on current data without a model call.

- Only the chat's owner can list or run one.
- Saving, and reading the script and resolved connectors, need a token the LLM Pipeline signs (`X-Automation-Token`). A browser cannot do either.
- A run never adds a chat file or version. Only the last successful run is kept, in the row itself (20 MB cap), so deleting a chat removes it by cascade.
- Saving again for the same files replaces the automation and its Latest run.
- Deleting one of several covered files drops it from the outputs and clears the Latest run.
- A run uses the person's one sandbox, cleared first, so it is refused as busy while chat code runs, and chat code is refused while it runs. That claim is in-process (`sandbox_claim_ee.py`), which holds only with one LLM Pipeline worker.
- The run itself is `apis/llmpipeline/.../sandbox/automation_ee.py`. Reads are enforced by Corsair (`readOnly` on `/api/corsair/invoke`).
