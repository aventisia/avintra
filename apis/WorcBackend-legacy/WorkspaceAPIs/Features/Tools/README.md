# Tools

The Tools feature has two stores. Custom tools belong to a person or a space and live in
`ai_Tools`. Library tools are the SaaS integration catalog every tenant starts from and live
in `ai_PlatformTools`; a tenant's choice to switch one on lives in `ai_TenantPlatformTools`
as a row per tenant and tool.

## Library catalog

- The Corsair `seed:tools` command (also run by the release pipeline) fills the catalog from
  the Corsair plugin registry: one row per SaaS integration, named after the product display
  name. The application never seeds the catalog at startup.
- The display name is the identity. Running the seeder again updates the row in place,
  keeps its id, and never overwrites an operator-set disabled flag.
- `apis/corsair/src/data/popular-tools.json` lists the curated popular names. A row is popular only
  when its display name matches one of those names ignoring case; a duplicated, unmatched,
  or ambiguous name is logged as a warning and the seeding continues.

## Tenant enablement

- A row in `ai_TenantPlatformTools` means the tenant has the tool switched on. There is no
  off flag: switching off deletes the row and records nothing else. Both catalog and mapping
  rows are tenant-specific; no environment or space column exists, and none is filtered on.
- Popular tools are mapped for a tenant lazily, the first time anyone in that tenant opens
  Tools, and only when that tenant has no mapping rows at all. Any existing row means the
  tenant has already chosen, so a newly popular tool is never forced on it. Tenant creation
  is untouched. A tenant that switches every tool off has no rows left, so the popular set
  is mapped again on its next visit.
- The library list is the existing `GET tools/platform` list. Each row carries the calling
  tenant's on/off state in the existing `IsActive` field and the curated mark in `IsPopular`;
  custom tools keep their stored `IsActive` meaning.
- Switching a tool on or off is per tenant and applies across its spaces and environments.
  It is gated to tenant-admins and orchestrator-managers, and the request must state
  `isEnabled` explicitly; a body without it is rejected. A catalog-disabled tool cannot
  be switched on and answers `400`.
- Switching on records who did it and when. The usable-tools lists and the flow builder show
  the tenant's custom tools plus the library tools it has switched on. A switched-off tool
  only disappears from those lists; flows already using it keep running, and publishing a
  flow that uses a switched-on library tool still passes the existing publish check.

## Deletion

Deleting a tenant through the workspace tenant-deletion path removes that tenant's mapping
rows. The catalog rows in `ai_PlatformTools` are shared and are never deleted with a tenant.

## Custom-tool names

A custom tool may not take a name that another tool already uses. The check is a
trimmed, case-insensitive exact match against the calling tenant's custom tools and
against every library catalog display name, and it runs when a tool is created and
when it is renamed. A colliding library name is reported as "already exists as a
library tool"; a colliding custom name keeps the existing message. Rejected requests
create or change nothing, and tools created before this rule keep their names.

A custom action name is `<tool name>_<operationId>`; saving a tool with an action whose
name matches a built-in action (`translate_text`, `outlook_send_email`,
`workspace_navigate`, `end_call`, `hold_call`, `delegate_to_manager`, `run_python`,
`run_skill_script`, `save_automation`) ignoring case is refused with a message naming
the action. The rule applies to create and update, including actions synthesized from
manual operations.

`avintra_queues` is reserved for the built-in Avintra Queues tool, which works on the
queues the calling agent may use under Agent access. The agent's access applies, so the person using
the agent needs no queue access of their own.

`avintra_m365_outlook` and `avintra_m365_sharepoint`, and their action names, are reserved for the
built-in application-access Microsoft 365 tools. A saved agent entry holds a credential name,
actions and the mailbox or site addresses it may act on. `POST cloud-connector/m365/agent-tool/run`
takes all three from the saved agent version, never from the caller: the caller picks only one of
the saved actions and addresses. Paths and ids from the model are checked so a call cannot leave
that mailbox or site. Updating or
deleting a draft first checks that the message is a draft, and SharePoint results carry no
download links. These tools are not in the usable catalog, so they are not canvas steps, and
website widget and phone calls are not offered them.

## Following redirects

A custom tool has a `FollowRedirects` setting, off by default, that lets its requests follow up to 5
redirects (Google Apps Script web apps answer every call with one). It is per tool, covers all of its
methods, and applies to the Playground test, Flow runs and Agent tool calls. Changing it does not reset
the verified state of the methods. Library tools have no such setting. The rules every hop follows live in
`apis/llmpipeline/app/features/custom_tools/README.md`.

## Usable catalog

The usable catalog lists the tenant's own custom tools plus the library tools that
tenant has switched on and that are not disabled in the catalog. Neither a
switched-off nor another tenant's library tool appears, and the response shape is
unchanged, so the flow builder and picker keep working as they do today.

## Platform kill switch

`ai_PlatformTools.IsActive` (default on) is the super admin's platform-wide switch,
separate from the catalog's hard `IsDisabled` flag. The Multi-tenant console page
`/sa/tools-library` lists every catalog row and flips it through
`POST tools/{id}/global-state`; `GET tools/platform/global` returns the full catalog
with that state. Both routes require the `SA` role.

A switched-off library tool disappears from the tenant library (`GET tools/platform`
filters `IsActive`), from every user's connector catalog, and from Home chat. The
tenant toggle refuses to switch on a globally-off tool, and the llmpipeline platform
loader treats `IsActive == false` as unavailable. Switching it back on restores the
tenant toggles and the user connections that were already made.

## User connector catalog (Home chat)

`ai_UserTools` holds one row per user and tool: exactly one of `PlatformToolId` /
`ToolId`, an optional `CredentialId`, the allowed actions and their approval modes
(`[{action, approval}]`), and `IsActive`. A unique filtered index keeps one row per
`(UserId, PlatformToolId)` and one per `(UserId, ToolId)`; catalog entries are
tenant-filtered and cascade with their user.

Endpoints on `ToolsController`:

| Method | Route | Purpose |
| ------ | ----- | ------- |
| `GET` | `my-connectors?addedOnly=` | Usable library tools plus accessible custom tools, with the caller's entry and credential state. |
| `POST` | `my-connectors` | Add a tool to the caller's catalog (reactivates an existing row). |
| `DELETE` | `my-connectors/{userToolId}` | Remove from the catalog; sets `IsActive = false` and keeps the credential. |
| `PUT` | `my-connectors/{userToolId}/actions` | Replace actions and approval modes (`auto`, `human`, `blocked`). Blocked actions are stored but never reach a turn. At least one non-blocked action is required. |
| `POST` | `my-connectors/connect` | Connect the named platform or custom tool with `oauth_2`, `api_key`, `bot_token`, or `none`. The request names a tool id, never a Vault credential id or name. A catalog entry is activated only when the connection succeeds; a failed attempt does not add or reactivate one. |
| `GET` | `my-connectors/{userToolId}/connection` | Read and finalize the caller's connection state after OAuth consent. |
| `DELETE` | `my-connectors/{userToolId}/connection` | Disconnect and delete the caller's personal credential. |

Every newly connected library or custom-tool action defaults to `auto`, so enabling a
connector in Home chat does not also require per-action approval. Users can change any
action to `human` or `blocked`; saved choices are preserved. Entries created under the
old default (`human` on non-read-only actions) are moved to `auto` by a one-time
migration; an entry whose saved approvals differ from that old default is left
untouched. Blocked actions stay private. A custom tool defines its own methods, so a
`GET` is not proof of a read; users can choose `human` for any action that needs
confirmation.

Cleanup of a replaced, removed, or deleted personal credential is tracked on the
connector entry and attempt. Any failed deletion keeps every failed credential id in
`cleanup_pending` and returns `ReconnectNeeded` with `cleanup_pending`; the next
connect, status, or disconnect request retries all retained ids. A connect reuses an
existing OAuth credential only when the owner's matching enabled credential still
exists, and both status and Home chat turn resolution require an enabled matching
source tenant OAuth app while an OAuth attempt is pending.

The connect dialog uses only the target tool id and submitted key fields. Each
connector DTO carries its server-owned `credentialFields` and the current
`authMethod`. Key connections use the same canonical flat field names as
validation and Corsair mirroring: GitHub takes `AccessToken`, Twilio takes
`AccountSid` and `AuthToken`, other library keys take `ApiKey`, and custom
tools submit their authentication-type fields (`username`/`password`,
`headerName`/`apiKey`, `parameterName`/`apiKey`, or `token`). Unknown or empty
fields are rejected. Connected key connectors expose Replace key and Remove key;
OAuth connections remain on the consent popup and use Change connection,
Reconnect and Disconnect. OAuth status remains `Pending` until the API confirms
consent and attaches the personal credential; only a `Connected` entry can be
resolved for a Home chat turn. Personal credentials are owner-scoped and do not
appear in Vault pickers or by-name lookup.

`UserToolService.ResolveHomeChatConnectorsAsync` is the per-turn gate. It only reads
rows the caller owns and that are still `IsActive`, re-checks the platform kill
switch, the tenant toggle, and custom-tool space/environment access. Custom-tool
space access also requires current membership in the Accounts space roster, not just
a Workspace resource-share row. It requires an attached credential whose owner and
type match unless the custom tool declares no authentication. Anything else is
dropped, so a forged id or credential never reaches a provider. Mentioned ids are
resolved even when their per-chat switch is off and
marked, so the planner binds that connector for the turn, and they are prioritized
before the connector cap. Personal (User-scope) credentials are only usable by their
owner; see the VaultCredential README.
