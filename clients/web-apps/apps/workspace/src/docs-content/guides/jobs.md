The **Jobs** page lets you track agent executions and their status, start a job by hand, and close or remove jobs. A job is a single run of an agent.

## Purpose

Use this page to monitor the health of your automations. See which jobs are running, which are scheduled, and which completed or failed, then inspect, edit, or close them as needed.

## The table

The page opens on the **History** tab. Use the **Current**, **Scheduled**, and **History** tabs to filter jobs by their lifecycle stage. The table shows these key columns:

- **Job** — the job identifier, shown as `agentName_version_jobId`. Click it to open the job details.
- **Status** — the current state of the job (see below).
- **Started at** / **Ended at** — when the job started and finished.
- **Duration** — how long the job ran.
- **Credits** — the credits the job consumed.

More columns, such as **Trigger type**, **Priority**, **Retry #**, **Execution location** and **Created by**, can be turned on or off from **View**.

Use the date-range filter next to the search box to limit the jobs shown. On the **History** tab you also see totals for jobs, agents and execution time, and an **Export** button that downloads the table as CSV.

## Job statuses

- **Created** — the job has been created but has not started running yet.
- **Running** — the job is currently executing.
- **Completed** — the job finished successfully.
- **Failed** — the job failed during execution.
- **Aborted** — the job was immediately terminated.
- **Canceled** — the job was canceled before it started executing.
- **Paused** — the job is paused temporarily and can be resumed later.
- **Resumed** — the job resumed after a pause or interruption.
- **Retrying** — the job is being retried after a failure.
- **Cleanup** — the job is being finalized/cleaned up.
- **Killed** — the job was forcefully terminated (e.g. exceeded its maximum execution time).

## Row actions (the three dots)

Each row has a **⋮** menu with these actions:

- **View** — open the job details.
- **Edit** — change the job's **Priority**, or turn on **Close job** to close it by hand with a **Closing status** and **Remarks**. Not available for jobs that are already Completed, Failed, Aborted, Canceled, or Killed.
- **Delete** — remove the job.

On the **Scheduled** tab you can select several jobs and delete them together.

## Creating a job

Click **Create job** to run an agent by hand. Fill in:

- **Agent** — the published agent to run.
- **Priority** — the job's priority.
- **Run on cloud** — turn off to run the job on a registered **Machine** instead, then pick the machine.
- **Input data** — optional JSON passed to the agent.
- **Existing job ID** — optional; reuse a job's ID so this run counts as a retry.

## Tips

- Use the **History** tab to review past executions and spot recurring failures.
- Use the search box to filter by agent name, version, or status.
