# Vault credentials

Configure-page feature that lists, creates, updates, shares, and deletes vault
credentials. The product label is "vault"; the backend feature, entity, and route are
`VaultCredential` (`/vault-credential`).

## Data flow

`useFetchVaultCredentials` runs two TanStack queries and merges them into one list:

- personal credentials: `GET /vault-credential/list`
- credentials shared with the current user: `GET /vault-credential/list/shared`

Both queries are keyed by space and environment, so switching space or environment
refetches. The merge keeps the widest status code and concatenates rows.

`VaultCredentialTable` renders `VaultCredentialTableSkeleton` while either query is loading or refetching
(`isLoading || isFetching`) and only renders the table or the empty state after both
queries have finished, so a partially loaded list never shows as empty.

## Credential picker and create deep link

Other Configure features (Knowledge Base embedding, email and message triggers, queues) list a
provider's space credentials with `VaultCredentialPickerField`, which calls
`GET /vault-credential/option-to-select?type=` and refreshes when the picker opens and when the
window regains focus. For credential writers (TA, OM, TD) its create row opens
`/configure/vault?e=vault&ca=create&rid=<uuid>&app=<type>` in a new tab. The create form reads
`app` once, preselects the matching option for its scope, then removes it from the URL.

The Tools wizard's Custom API tool credential and the Tenant Admin model provider credential use
`CredentialPicker` directly. The tenant create row opens
`/tenant/credentials?e=tenantVaultCredential&ca=create&rid=<uuid>&app=<type>` in a new tab, and the
same `app` handling preselects the model type.

## Space and environment scoping

The page operates on the current space and environment selected in the workspace shell.
Requests send the space headers (`getSpaceHeaders`); the backend resolves Central
(`SpaceId == null`) versus a specific space and the persisted `EnvType`. PROD
credentials are created/edited/deleted under backend guardrails; sharing them works in
PROD, so owners can add people, change or remove access, toggle tenant-wide access, and a
shared user can leave.

## Access and sharing

Each row shows its `accessLevel` (`Owner`, `FullAccess`, `View`, `Edit`, `Delete`).
Owned rows expose the full row actions menu, including `ResourceUserAccessDialog` to grant or
revoke access and toggle tenant-wide access, in Dev and PROD alike. Rows that are shared with
the user expose remove-from-shared-list and reconnect actions. Actions post
`ResourceTypeEnum.VaultCredential` to the resource-user-access flow.

Rows also expose `Assign Agents`, which opens the shared flow-assignment dialog. A non-empty
list restricts the credential to those agents and an empty list opens it again; the action
stays disabled on PROD rows.

## Corsair OAuth connect flow

OAuth-capable credential types (Outlook, Gmail, and catalog integrations with an
`oauth_2` auth mode) require consent after saving:

1. On submit, the mutation opens a popup inside the user gesture to avoid popup blockers.
2. The API response carries `oauthConnectUrl`; the popup is navigated to it.
3. `useOAuthConnect` polls `GET /vault-credential/{id}/oauth-status` (and listens for the
   callback `postMessage`) until consent completes, then the dialog closes.

Row actions allow reconnecting, testing the connection, and deleting.

## Tenant scope

The same table, form, mutations, and row delete serve tenant-level credentials through
`VaultCredentialScopeProvider` (`scope="tenant"`, default `space`):

- The Tenant Admin page `/tenant/credentials` (`TenantVaultCredentialsPage`) and the `tenantVaultCredential` crud dialog
  (also opened by the credential picker on a model provider page) provide the tenant scope.
- Tenant scope talks to `/tenant-vault-credential` with no space headers, keeps its list under `["tenant-vault-credential"]`,
  offers AI model types only (`getTenantVaultCredentialAppSelectOptions`), and hides sharing, agent assignment,
  bulk actions, OAuth and custom API tool.
- Tenant credentials never appear in the space `["vault"]` lists or pickers.

## Platform scope

`scope="platform"` reuses the same table, form, and mutations for platform-wide credentials that every tenant can consume
indirectly (never listed or picked by tenants):

- The Multi-tenant console page `/sa/credentials` (`PlatformVaultCredentialsPage.ee`, sidebar entry limited to `SA`) and the
  `platformVaultCredential` crud dialog provide the scope.
- Platform scope talks to `/platform-vault-credential`, keeps its list under `["platform-vault-credential"]`, offers AI
  model types only, and hides sharing, agent assignment, and bulk actions like tenant scope.

## Tenant OAuth apps and personal connectors

`getTenantVaultCredentialAppSelectOptions` now offers AI model types plus the
Corsair OAuth types (Gmail, Google Drive, Outlook, ...). A tenant OAuth credential
is the app every user connects through, so the tenant scope does not open the
consent popup on create; the form explains the per-user flow and Google's
Internal/External limits. Space and tenant scopes remain separate.

Personal credentials are created from Tools → My connectors, not from this table.
The connector dialog calls the owner-scoped `/vault-credential/personal` endpoints
and reuses `useOAuthConnect` with a personal status reader; personal rows never
appear in this table, its pickers or the tenant and platform lists.
