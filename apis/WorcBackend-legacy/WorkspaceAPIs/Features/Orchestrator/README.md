# Orchestrator

Dispatches agent jobs to machines and reports their progress. Three paths can hand a job to a
machine: the time-trigger scheduler, the runner's REST poll, and the machine's hub connection.
All three follow the same two rules.

## Claim before send

A job is only dispatched after it has been claimed in the database. The claim is one conditional
update: it matches the job id, `Status=Created`, and a machine id that is empty or already the
claiming machine. The claim wins only when the update reports exactly one affected row.

Because the database serializes that update, exactly one dispatcher can win a job. A loser must
not send anything: it skips the job. This replaces the older read-then-write assignment, where
two dispatchers could both read the same unassigned job and both send it.

## Recovery of unassigned jobs

Time-trigger jobs are created without a machine. If the scheduler cannot push them, they stay
`Created` and unassigned. The poll and hub-connect paths pick those jobs up and claim them, so a
job is never stuck when a machine was offline at trigger time.

Only the current `Time` trigger value is matched. Older text values written by previous versions
are not recoverable and are handled separately.

## Pushed but never started

A dispatch that the machine never starts leaves the job `Created` and bound to that machine, which
keeps the machine out of every dispatch path. A claim older than five minutes (`ClaimedOn`) is
therefore released before the next pick: the job goes back to unassigned with its retry count
increased, and the machine can be selected again. A bound job without a claim timestamp counts as
expired, so rows stuck before this rule are released on the next pick.

## Delivery result

A dispatch is `delivered` as soon as the command has been handed to the machine's connection.
Notifications sent afterwards (chained pull, tenant broadcasts) are best effort: if one of them
fails, the job stays delivered and is not released, because the machine already has the command.

When a dispatch is not delivered, the job is released back to unassigned, and the machine's
pending-job marker is cleared only if it still points at that job. The marker is not cleared when
another dispatch has already replaced it.

## Single pod assumption

Machine presence and pending-job markers live in memory in this API process. The database claim
guarantees one winner across the dispatch paths, and the poll additionally holds a transaction
scoped advisory lock per machine. Running more than one WorkspaceAPIs pod would need those
markers to move to shared storage.

## Queue access

Queue reads and writes share one access helper (`QueueAccess/QueueAccessHelpers.cs`) instead of
calling the resource-share lookup directly. A person's access comes from queue creator ownership,
`ResourceUserAccess` share rows (`Owner`, `FullAccess`, `Edit`, `View`, `Create`, `Delete`), the
queue's space-scoped `IsTenantWideAccess`, and legacy `QueueUser` rows. Legacy `QueueUser` and
`Everyone` access grant read access (and processing on User queues) only; they never grant queue
settings or membership changes.

- Work item read: creator, Owner, Edit, View, `FullAccess`, `Create`, `Delete`, Everyone in the
  queue's space, legacy `QueueUser`, or an assigned agent run.
- Work item processing: User queues allow creator, Owner, Edit, View, Everyone, legacy `QueueUser`,
  or an assigned agent run; `Create` and `Delete` shares read but do not process. Agent queues need
  creator, Owner, Edit, or an assigned agent run.
- Queue settings, membership, event update, and legacy Configure updates need Owner or Edit.
  Sharing and queue deletion need creator or Owner. `IsTenantWideAccess` changes need creator or
  Owner.
- Adding items needs Owner, Edit, or `Create` share, a run claim, or a tenant API key with
  `createQueueWorkItem` on the `queue/workitem` create routes or legacy `queue-transaction/data-items`.
  Item deletion needs Owner, Edit, `Delete` share, or a run claim.
- Every action by item ID resolves the item to its queue and checks the queue's `EnvType` against
  the request environment. Queue name lookup resolves one record in the request space and
  environment, then authorizes that same record.

Queue nodes carry a server-signed short-lived `X-Queue-Run-Claim` issued with the job's execution
graph or cloud execution context. The claim binds tenant, job, flow, and flow version; validation
requires a running job whose saved flow matches, and restricts access to the flow's environment.
The graph endpoint only issues it to the job's owner or assigned machine, and the claim audience
and type keep it from signing in as a user token. A run may use an open queue or a restricted
queue assigned to its saved flow graph; called sub-flows join the claim only when their
call/block nodes are enabled, their versions are not archived, and a flow or version author can
access them. Queue history events are tenant-filtered and follow the work item's queue access.
`POST queue-transaction/data-items` uses the same tenant API key permission
(`createQueueWorkItem`) as the `queue/workitem` create routes.

A non-empty `X-Space-Id` header or `spid` claim must match a space the authenticated caller
belongs to (the tenant's default Central space is open to every tenant user); WorkspaceAPIs
checks membership with AccountsAPIs before the endpoint runs and refuses other spaces with 403.
`GET queue/by-agent/{flowVersionId}` requires access to the published flow version or, for a
draft, its parent flow, and lists only queues the caller can read with their real access level.
