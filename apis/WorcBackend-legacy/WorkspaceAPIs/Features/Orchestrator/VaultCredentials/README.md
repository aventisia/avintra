# VaultCredential

Backend credential store for the Workspace app. The product feature is the "Vault"
page; the persisted record is a vault credential.

## API surface

`VaultCredentialController` exposes `[Route("vault-credential")]`:

| Method | Route | Purpose |
| ------ | ----- | ------- |
| `GET` | `list` | Personal credentials for the current user. |
| `GET` | `list/shared` | Credentials shared with the current user. |
| `POST` | `is-available` | Name-availability check for create/rename. |
| `GET` | `option-to-select` | Credential options for dropdowns. |
| `GET` | `{vaultCredentialId}` | Credential metadata by id. |
| `GET` | `by-name/{vaultCredentialName}` | Credential metadata by name. |
| `POST` | `` | Create. |
| `PUT` | `` | Update. |
| `DELETE` | `{vaultCredentialId}` | Delete one. |
| `POST` | `delete-multiple` | Delete many. |
| `GET` | `decrypted-data/{vaultCredentialId}` | Metadata plus decrypted key-values. |
| `GET` | `decrypted-data/by-name/{vaultCredentialName}` | Metadata plus decrypted key-values by name. |
| `POST` | `{vaultCredentialId}/connect-link` | Mint a Corsair OAuth connect link. |
| `GET` | `{vaultCredentialId}/oauth-status` | Corsair OAuth connection status. |
| `POST` | `{vaultCredentialId}/connection-test` | Connection test (Corsair, or a token request for `Microsoft365Application`). |

## Scoping invariants

- **Tenant**: every row carries `TenantId`; queries are tenant-filtered.
- **Central vs space**: `SpaceId == null` is the tenant-wide "Central" space. The
  `WorkspaceDbContext` query filter scopes reads to `CurrentSpaceId`: `Guid.Empty`
  resolves to `SpaceId == null`, any other value resolves to `SpaceId == CurrentSpaceId`.
  `WorkspaceDbContext` auto-stamps `SpaceId` on save from the current request context.
- **Environment**: `EnvType` (`ConfigureEnvironmentType`) is part of the identity of a
  credential. New rows default to `Dev` and persist the current tenant environment.
- Credentials are resolved by name in tenant-wide flows (triggers, connectors, Corsair);
  those lookups bypass the space filter and resolve deterministically (request space,
  then Central, then oldest).

## Uniqueness

A database unique index exists on `(TenantId, SpaceId, EnvType, Name)`, but the service
enforces a **tenant-wide** rule on `(TenantId, EnvType, Name)`: a name cannot be reused
in any space of the same tenant and environment. Create/update therefore query with
`IgnoreQueryFilters()` to check every space.

## Access and sharing

`IsTenantWideAccess` exposes a credential to all users in the tenant. Otherwise access is
controlled through `ResourceUserAccess` rows keyed by `ResourceTypeEnum.VaultCredential`, with
`ResourceAccessTypeEnum` levels (`Owner`, `FullAccess`, `View`, `Create`, `Edit`,
`Delete`). Personal lists mark owned rows `Owner`; shared lists resolve the grant through
`IResourceUserAccessService.GetResourceAccessAsync`. Delete operations also remove the
credential's `ResourceUserAccess` rows.

Agent access uses the shared flow-access list (`agent_ResourceFlowAccess`, keyed by
`ResourceTypeEnum.VaultCredential`). Saving a non-empty agent list restricts the credential
(`IsResourceAccessRestricted`) to exactly those agents; saving an empty list is the only way
to open it again. Publishing an agent that references a restricted credential it is not
assigned to fails at publish time. Production clones copy the flag and gain missing
flow-access rows add-only. Delete operations also remove the credential's flow-access rows.

## Environment guardrails

PROD rules are enforced in the service via shared guards:

- `CreateResourceGuard` blocks creating credentials in PROD.
- `ProdResourceUpdateGuard` blocks editing a PROD credential.
- `DeleteResourceGuard` blocks deleting a PROD credential, including a non-PROD twin
  that shares the same name as a PROD credential.

## Corsair mirroring

Credentials that map to Corsair plugins are mirrored to the Corsair sidecar on create
and update (best-effort). API-key plugins store the secret value; OAuth-capable types
store tenant-scoped integration keys and require a consent flow:

- Create/update returns an `oauthConnectUrl` for OAuth-capable types.
- The frontend opens the URL and polls `oauth-status` until consent completes.
- `VaultCredential.Id` is used as the Corsair connection/tenant handle.
- `SyncCredentialToCorsairAsync` re-syncs a credential that was inserted directly
  (for example during Production publish cloning).

Types are supported through `CorsairConfigRepository` plugin mappings; the
"VaultCredentialType"/"Vault credential" terminology in Corsair/CloudConnectors code refers to a
credential type, not a legacy entity.

### Per-credential OAuth registration and per-service types

Each OAuth credential now owns its provider plugin instance
(`<plugin>__<credential-id>`), so saving one credential never changes another
credential's OAuth app registration.

- The one-off database script renames `M365` to `Outlook` and `GoogleWorkspace` to
  `Gmail` before the build that deploys this change:

  ```sql
  UPDATE "vault_Credentials" SET "Type" = 'Outlook' WHERE "Type" = 'M365';
  UPDATE "vault_Credentials" SET "Type" = 'Gmail' WHERE "Type" = 'GoogleWorkspace';
  ```

- `CorsairOAuthAliasBackfillHostedService` runs at startup and asks the sidecar to copy
  each credential's legacy base-plugin tokens onto its own instance, so existing OAuth
  connections keep working without a reconnect.

Vault credential types map one-to-one to Corsair plugins (`Outlook`, `Teams`,
`Onedrive`, `Sharepoint`, `Gmail`, `Googlecalendar`, ...). `M365` and
`GoogleWorkspace` are not valid types in this release.

`Excel` is the exception: it is a platform-only flat type for the in-house Excel
connectors, uses the same app-only Microsoft form, and is not mirrored to Corsair.
The rename script above leaves Excel-node flows working (connectors resolve their
credential by name), but the Excel dropdown only lists `Excel` credentials, so users
create one before selecting a credential for an Excel node.

### Microsoft application access

`Microsoft365Application` is the app-only (client credentials) type: `ClientId`, `ClientSecret` (encrypted) and
`AzureTenantId`, all required, with no Corsair plugin and no consent flow. `option-to-select?type=<service>&applicationAccess=true`
lists it together with credentials of `<service>` that have an `AzureTenantId`; only the in-house Microsoft 365 steps and
the email and message triggers ask for that. The connector and trigger token paths resolve by name and read the same
three fields, so they do not check the type.

Delegated Outlook, Excel and SharePoint forms no longer ask for a tenant ID (Corsair signs in through `/common`); it shows only on a
credential that already has one. An update never deletes a stored tenant ID the form could not show.

## Persistence and compatibility

`VaultCredential` owns `EncryptedKeyValue` rows (cascade delete) that hold the encrypted
secret fields; the `Data` column stores the sanitized JSON payload.

Legacy `ResourceType` strings persisted before this rename (the former credential and
`Vault` values) are backfilled to `VaultCredential` by the
`RenameAppSecretToVaultCredential` migration. The legacy `Vault` entity, its table
(`Vaults`), controller, service, repo, and DTO were removed; the `RemoveVaultEntity`
migration drops the table.

## Tenant-level credentials

A credential has a `Scope` (`VaultCredentialScopeEnum`): `Space` (the default, everything above) or
`Tenant`. Invariant: a `Tenant` row has `EnvType == Any` and `SpaceId == null`, and is not a Central row.

- The `WorkspaceDbContext` query filter excludes `Tenant` rows, and the `SpaceId` stamp on save skips them, so no
  space list, picker, by-id or decrypt endpoint on `VaultCredentialController` can see one. Code that must see them
  (tenant endpoints, provider credential resolution, StreamingChat) uses `IgnoreQueryFilters()` and filters on `Scope`.
- Admin endpoints live on `TenantVaultCredentialController` (`tenant-vault-credential`, role `TA`): `list`,
  `option-to-select`, `is-available`, `POST`, `PUT`, `DELETE {id}`. AI model provider types only
  (`IsAllowedTenantCredentialType`: a `LLMProviderTypesEnum` name or `GoogleGemini`, with no Corsair OAuth plugin).
- Uniqueness: a tenant name is unique among tenant credentials and against every Dev/Prod/space credential of the
  tenant, and the other way round. Update never changes a name. The service checks this; the filtered unique index
  `IX_vault_Credentials_TenantId_Name_TenantScope` (`TenantId`, `Name` where `Scope = 'Tenant'`) backs it, because the
  `(TenantId, SpaceId, EnvType, Name)` index treats the NULL `SpaceId` of tenant rows as distinct. A race on create
  answers 409.
- Delete is blocked while a `TenantModelProvider` references the credential (`CredentialId`); the message names the provider.
- `TenantResolver.ResolveEnvType` accepts only a trimmed, case-insensitive `dev` or `prod`; anything else is Dev, so a
  forged env header cannot reach `Any`.
- Decrypt: only an enabled (`!IsDisabled`) tenant credential is returned, and only by `decrypted-data/by-name/{name}` and only with a valid `X-Model-Call-Token`
  (`ModelCallTokenHelper`: HS512, signed with `JWT_SECRET_KEY`, `iss` `https://{APP_BASE_URL}`, `aud`
  `https://{APP_BASE_URL}/model-credential`, claim `cred` = the name, 60 s). The LLM pipeline mints it only for model calls
  (`model_call=True` in `vault_credential_manager.py`), and the token reaches only a credential that an enabled
  `TenantModelProvider` uses (`TenantCredentialAccessEnum.ProviderCredentials`). A listing token (claim `lst`, minted by the
  pipeline only when it lists a provider's models) sent by a tenant admin (`TA`) reaches any tenant credential (`All`), so an
  admin can list the models of a credential before an enabled provider uses it; the `lst` claim without the `TA` role stays
  `ProviderCredentials`. Otherwise the response is identical to a missing name.
- Provider credential id-to-name resolution (StreamingChat, `TenantModelProviderService`) goes through
  `IVaultCredentialRepo.GetProviderCredentialNamesAsync`.
- Older provider rows keep their space credential (shown as "legacy"). Roll back by reverting the migration
  `AddTenantScopeToVaultCredentials`: its `Down` deletes the tenant rows first (otherwise they would turn into Central
  credentials), and existing space credentials are untouched.
- Write roles on `VaultCredentialController` (`CredentialWriterRoles`: `TA,OM,TD`) cover create, update, delete,
  delete-multiple, `connect-link` and `connection-test`; reads stay open to every tenant user.
- Not done on purpose: `TenantModelProvider.CredentialId` has no foreign key (legacy rows may point at deleted space
  credentials, so adding one would fail on existing data); the in-use check on delete is the guard.


## Platform-level credentials

A platform credential is managed by the super admin (role `SA`) and is not tenant data: it lives in the Accounts DB table
`PlatformVaultCredentials` (`AccountsAPIs/Entities/PlatformVaultCredential.ee.cs`), so the `IMustHaveTenant` filter of
`WorkspaceDbContext` is untouched. Tenants and space users never list, pick, edit, delete or decrypt one; they benefit
only through platform-level integrations, such as the platform-credits fallback of the LLM pipeline.

- Write path: `PlatformVaultCredentialController` (`platform-vault-credential`, role `SA`: `list`, `is-available`, `POST`,
  `PUT`, `DELETE {id}`) validates and encrypts with `IVaultCredentialService.ValidatePlatformModelCredential`, then
  forwards the validated payload with the caller's `Authorization` header to `sa/platform-vault-credential` on AccountsAPIs,
  the only writer of the table. Workspace reads it through `TenantDbContext.ReadOnlyPlatformVaultCredentials`.
- Rules: AI model provider types only (same allowlist as tenant credentials), one credential per type, names unique across
  the platform, no type change after creation. A blank secret on update keeps the stored one; on create a model type that needs a secret (every type except Ollama)
  is refused with 400 when all its secret values are blank. Delete is not blocked by
  provider usage: with no platform credential the pipeline falls back to its environment keys.
- Decrypt: only `vault-credential/platform-model-credential/{provider}` (`PlatformModelCredentialController`) returns a
  secret, resolved by provider type, and only with a valid `X-Model-Call-Token` whose `cred` claim is `platform:{provider}`.
  Without it the response is a plain not-found. The route provider is matched against the stored type ignoring case,
  `_` and `-`, with `gemini`, `google` and `googleai` meaning `GoogleGemini`, so the pipeline's provider names resolve to
  the stored enum names. The LLM pipeline tries it first in `resolve_credentials` for non-BYOK
  calls, then falls back to its environment keys with platform credits as before.
- `CreatedByUserId` / `LastModifiedByUserId` reference `AspNetUsers` with `Restrict`, so deleting a super-admin user
  cannot silently delete platform credentials.
- Rollback: delete the rows and revert the Accounts migration `AddPlatformVaultCredentials`; tenant, space and
  environment credentials are untouched.

## User-scope personal credentials

A third `Scope` value, `User`, backs Home chat connectors. Invariants:

- `SpaceId == null`, `EnvType == Any`, never tenant-wide, owner is
  `CreatedByUserId`.
- The `WorkspaceDbContext` query filter matches `Scope == Space` only, so no
  space list or picker sees one through the normal filter. Personal rows are
  never resolved by name: the shared by-name decrypt deliberately excludes
  `Scope == User`, so a flow config cannot name one and run it with the
  runner's connection. They are reachable only through
  `PersonalVaultCredentialController` or the by-id decrypt route, which adds the
  caller's own `User` row explicitly for connector execution; tenant and
  platform routes filter on their own scope. Code that must see personal rows
  uses `IgnoreQueryFilters()` and filters on `Scope == User`.
- Uniqueness: `(TenantId, CreatedByUserId, Name)` among User rows, through the
  filtered index `IX_vault_Credentials_TenantId_CreatedByUserId_Name_UserScope`.
  `IsVaultCredentialNameAvailableAsync` and the space/tenant checks skip User rows.
- Only the owner reads or uses one; admins can revoke (delete) but not read or use
  one. `VaultCredentialController` never lists them.
- `PersonalVaultCredentialController` no longer exposes list/selectable, create,
  connect-link, or OAuth-status endpoints. Home chat credentials are created,
  connected, polled, and disconnected through the owner-scoped
  `ToolsController` `my-connectors` routes; only the internal Vault service can
  create or inspect a personal credential. The controller's `DELETE {id}` path
  remains owner/admin-revoke scoped.
- A key-based personal credential validates and encrypts like a space credential
  and mirrors to Corsair through its own connection id. An OAuth personal
  credential copies the client id and secret of the tenant OAuth app of the same
  type into its own per-credential plugin instance and asks for consent.
- Deleting a personal credential clears connector entries that referenced it and
  marks them `credential_missing`; pending connect attempts for the deleted
  credential are failed or completed instead of holding a dangling id.

## Tenant OAuth apps

A tenant OAuth app is a `Scope == Tenant` credential of a Corsair OAuth type
(`CorsairPluginResolver.ResolveOAuthPlugin`, for example Gmail, Google Drive,
Outlook). It stores the tenant's client id and secret; it is not a connection.

- `IsAllowedTenantCredentialType` accepts model provider types and Corsair OAuth
  types, plus Twilio for the tenant telephony setting.
- Creating the app does not start consent. Each user starts consent from Home chat
  or Tools → Library through `my-connectors/connect`, which prepares a personal
  connection and mirrors the app's client id/secret under that credential's plugin instance
  (`<plugin>__<credentialId>`).
- Updating the app re-mirrors every dependent personal credential, so a rotated
  secret keeps existing connections working without a reconnect.
- Deleting the app unmirrors the dependents; their owners see Reconnect once an app
  of that type is set up again. Deleting a dependent's credential removes its
  Corsair instance.
