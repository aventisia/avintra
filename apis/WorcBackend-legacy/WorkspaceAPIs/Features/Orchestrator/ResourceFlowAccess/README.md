# Resource Flow Access

This feature stores which flows may use a given resource. It is the flow-side sibling of the
people-sharing table (`ResourceUserAccess`): one row links a resource to one flow, one flow can have
many linked resources, and one resource can have many linked flows. The list is tenant-scoped
only; it does not carry a space.

## What the list is

- A single table, `agent_ResourceFlowAccess`, keyed by tenant, resource type, resource id,
  and flow id, with a unique index over all four.
- The resource id is a loose id (no foreign key) because the resource is polymorphic; only
  the flow side carries a foreign key to `agent_Flows`.
- Access is granted per flow, so every version of that flow inherits the grant.
- Rows are tenant-scoped only. They do not carry a space; the resource side keeps its own
  space scoping. New assignment picks are scoped to the current space (Central sees only
  spaceless flows); already-assigned cross-space rows stay valid so a re-save never forces
  their removal.

## Restricted flag

- Restricted or open is stored on the resource (`Tool.IsResourceAccessRestricted`,
  `Queue.IsResourceAccessRestricted`, `ConfigStore.IsResourceAccessRestricted`,
  `VaultCredential.IsResourceAccessRestricted`, `KnowledgeBase.IsResourceAccessRestricted`,
  and `Skill.IsResourceAccessRestricted`), not inferred from the rows. A restricted
  resource is usable only by the flows listed; a restricted resource with no rows is
  usable by no flow.
- Saving a non-empty list restricts the resource. Saving an empty list is the only way to
  open it again, so removing rows by other paths (archive, flow delete) never lifts a
  restriction.
- New resources of every wired type are created restricted with no rows, so access is
  granted only by assigning agents.
- Existing gates still apply. An open resource does not bypass a resource's tenant-wide flag
  or its people-sharing rows.
- Adding a flow requires the caller to own it or have Owner or Can edit access, including a
  shared Owner/Can edit row or a legacy Owner/Edit membership; a view-only share (direct or
  Everyone) is not enough. Flows already on the list can be kept or removed by any editor of
  the resource.
- Assignment candidates are scoped to the current space (Central sees only spaceless flows),
  but the grant itself carries no space: the resource and the flow already carry their own
  `SpaceId`, so already-assigned cross-space flows keep working and stay re-saveable.
- Publish checks the restriction in the current environment and, after the Prod clones
  exist, in Production as well, so a Dev-open resource that is still restricted in Prod
  fails publish instead of failing the published run. The Prod
  clone's flag and rows are copied add-only and are enforced at run time for published
  agents. The Dev resource's people-sharing rows (`ResourceUserAccess`) are copied to the
  Prod clone as well, so users shared in Dev keep access in Prod; the add-only rule keeps
  any Prod rows set by an OM. A Dev Owner arrives as Full access, so the clone's
  creator stays its only Owner.
- When a save restricts the resource, the response lists, in `unassignedPublishedFlows`, the
  published flows whose publish would resolve the resource's name to this resource but that
  are not on the list.

## Where the pieces live

- `ResourceFlowAccessService` provides the one reusable bulk assign/list flow, the
  batch `GetAssignedFlowIdsAsync` read used for publish enforcement, and
  `ValidateRunResourceAccessAsync` for run-time enforcement.
- `ResourceFlowAccessController` exposes the bulk-only routes under `resource-flows`;
  there are no per-link create/update/delete routes. `POST resource-flows/assign` carries
  the resource type, resource id, and the complete flow set in its body;
  `GET resource-flows/{resourceType}/{resourceId}/assigned-flows` lists only the flows that
  already hold access, with each flow's type, non-archived version count, and latest
  modification time across the flow and its versions. The one extra read,
  `GET resource-flows/{resourceType}/{resourceId}/linked-share-candidates`, is described
  under Linked share candidates below.
- `SearchByQueryController.SearchFlowAsync` (`GET search/flow`) searches non-block flows by
  name in the current space (Central sees only spaceless flows) across the flows the caller created or has Owner or Can edit access to, including legacy Owner/Edit memberships, excluding view-only shares and Everyone-only access; an empty query returns the 10
  most recently created flows. Its sole caller is the assignment dialog, so the space rule
  lives here intentionally. An optional `types` query array narrows the result to the
  given `FlowTypesEnum` values instead of the non-block default. Flows whose every version
  is archived are excluded. Results carry the same version count and modification time as
  the assigned list.
- `FlowBuilderService.PublishFlowVersionAsync` enforces the check at publish time: it blocks
  with a 403 when the publishing flow is not listed on a restricted referenced tool, queue,
  config store, vault credential, knowledge base, or skill, in the current environment and
  again in Production after the Prod clones exist. Config store references are collected
  from `{{__config__<name>}}` placeholders in string node input values. Definition
  resolution is the enforcement point for publish; run time uses the separate validator
  described below.
- `GET queue/by-agent/{flowVersionId}` stays for the studio. It resolves the version space-free,
  then requires the caller to have access to the parent flow of a draft version or to the published
  version itself (403 otherwise). It lists the queues the caller can read among those assigned to
  the agent plus open queues in the current space and reports each queue's effective access level,
  omitting assigned restricted queues the caller cannot read. An unknown version is a 404.
- PROD parity lives in `FlowBuilderService.EnsureProdToolsAsync`,
  `EnsureProdQueuesAsync`, `EnsureProdConfigStoresAsync`,
  `EnsureProdVaultCredentialsAsync`, `EnsureProdKnowledgeBasesAsync`, and
  `EnsureProdSkillsAsync`, which copy a Dev resource's flow
  set and people-sharing rows onto its Production clone. Vault credentials are matched by
  name and space. The sync is add-only: it adds missing rows and sets the restricted flag
  when Dev has it, but never removes rows or lifts a restriction set directly on Prod by an
  OM. PROD edits stay blocked by the OM-only guard.
- Flow rows are removed when the resource is deleted (`ToolService`, `QueueTableService`,
  `ConfigStoreService`, `VaultCredentialService`, `KnowledgeBaseService`, `SkillRegistryService`), when archive deletes an orphaned Prod resource
  (`AgentTableService`), when archiving every non-archived version of a flow
  (`AgentTableService` and `AssistChatService`; a failure fails the archive), when a tenant
  is deleted (`ManageTenantService`), and by database cascade when the flow is deleted.
  Archiving a version while a sibling stays active keeps the rows, because sibling versions
  share them. Unarchiving does not restore removed rows. Removing rows never opens a
  restricted resource.

## Queues

- Queues used the older `QueueFlowVersion` table, one row per queue and flow version with an
  `AccessType`. That table is gone (dropped by `MigrateQueueAgentAccessToResourceFlowAccess`).
- The migration kept one row per queue and flow when any version of the flow was linked.
  This widens access on purpose: a flow linked through one version is now usable by every
  version of that flow. `AccessType` was not carried over and is not enforced anywhere;
  rolling the table back restores its shape only, never the per-version rows.
- Emptying a queue's list is the way to make it open again, exactly as for tools.

## Current rollout

- The Tool, Queue, ConfigStore, VaultCredential, KnowledgeBase, and Skill resource types are wired.
  Other configure types keep their existing behavior and will adopt the same list later.

## Lending a Microsoft 365 credential

- The built-in Microsoft 365 agent tools let a published agent use its credential for a person
  who has no access to it. This happens only when the credential is restricted and lists the
  agent. An open credential lends nothing: the person needs their own access.
- Testing an unpublished agent needs the tester's own access, and publishing is refused unless
  the publisher has their own access to the credential.
- A published agent uses the Live credential. Removing the agent from that credential's list stops
  the lending at the next call. Remove it from the Test credential too: publish only ever adds to the
  Live list, so the next publish that uses the credential would copy the Test entry back. Removing it
  from the Test credential alone stops nothing.
- Each published version keeps the actions and addresses it was published with. Publishing a narrower
  version does not take anything away from an older one.
- A run looks for the credential only in the agent's space and in Central.

## Run-time enforcement

- Every agent run validates the saved configuration before any step executes. The check
  resolves each referenced queue, tool, credential, config store, knowledge base, and skill
  in the run's environment (Dev for draft versions, Prod for published ones), including
  agents and blocks called by the flow, and refuses to start when the flow is not assigned
  to a restricted resource. The denial message names every blocking resource. Called-agent
  traversal follows only enabled call/block nodes and sub-flow versions that are not archived
  and that a flow or version author can access; the same rule scopes run claims and the
  sub-flow graphs returned with a job.
- Gates: the manual/API run (`ExecuteFlowStep1Service`) returns 403 and creates no job; a
  triggered or cloud job (`CloudJobExecutionService`) is marked `Failed` with the message;
  the desktop graph fetch (`ExecutionGraphService`) returns 403 and marks the job `Failed`
  (only the job owner or its assigned machine may fetch a graph);
  the chat stream (`StreamingChatService`) yields one error chunk.
- A validator failure (500) is never reported as a denial: the manual run and the graph
  fetch return 500 without touching the job, a triggered or cloud job is marked `Failed`
  with the validator message, and the chat stream yields that message.
- Names are matched case-insensitively, the same way run-time resource resolution matches
  them, so publish and run agree on which resource a reference means.
- Any-agent resources never block, and the check is read-only: it changes no assignment.
- Still not covered: publish-time collection scans only the root graph, so config store
  references held only inside subflows are not checked at publish; names generated at run
  time by node output (only saved references are scanned); and restrictions changed while a
  run is already executing.

## Studio pickers

- `GET knowledge-base/kb-to-select` and `GET skill-registry/skills-to-select` take an optional
  `flowId`. With it, a restricted knowledge base or skill is listed only when the flow is on its
  list, so the agent builder never offers an item that run-time enforcement would refuse. Without
  it, the lists are unchanged (the Workspace app passes none).
- `GET vault-credential/option-to-select`, `GET tools/usable`, `GET tools/usable/catalog` and
  `POST config-store/fetch` take the same optional `flowId` and apply the same rule to credentials,
  custom tools and key stores. Platform tools carry no restriction flag, so they always list.
  `tools/usable/{id}/operations` stays unfiltered because it describes a tool already chosen.
- `GET queue/by-agent/{flowVersionId}` lists the queues assigned to the agent plus open
  (unrestricted) queues the caller can read, matching what run-time validation allows. Queue
  nodes also send a server-signed run claim on every call so an assigned run keeps its access
  even when the runner has no personal queue share.

## Linked share candidates

- `GET resource-flows/{resourceType}/{resourceId}/linked-share-candidates?userIds=a,b` lists the
  queues, key stores, credentials, tools, knowledge bases and skills an agent uses, so the share
  dialog can offer to share them in the same save. `userIds` are the people being added.
- Only `Flow` and `FlowVersion` are accepted; anything else is 400. An unknown id is 404, and the
  caller must be able to read the agent's shares (its creator, tenant-wide access, or an existing
  share row) or the answer is 403, so strangers cannot enumerate an agent's items or their owners.
- Discovery reuses the run graph and the run resolvers, so a `Flow` share resolves the Dev items of
  its newest non-archived version and a `FlowVersion` share resolves `IsPublished ? Prod : Dev` in
  the flow's space. Called agents and blocks are walked recursively with the usual cycle guard; a
  trigger and a called agent itself are never listed. Legacy GUID credential values are normalized
  to names before resolution, the same way publish normalizes them.
- Each candidate carries its `name`, the creator's `ownerName`, `isTenantWideAccess`, `canShare`
  (creator or Owner row, via `IResourceUserAccessService.CanShareResourceAsync`) and
  `userIdsNeedingShare`: the recipients that are not the creator, when the item is not open to
  everyone and no share row exists yet.
- The endpoint is read-only. It writes no share row and changes no tenant-wide flag: the dialog
  shares each candidate through the existing bulk route, so that route's creator-or-Owner rule and
  add-only behaviour stay authoritative.
