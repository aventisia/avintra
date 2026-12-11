import { getDistinctVaultCredentialAppSelectOptions } from "../vault-credential-config/constants/vault-credential-app-select-options.constant";

// IMPORTANT NOTE: stored trigger/queue providers still carry the pre-flattening family
// names; the vault now stores per-service types (M365 -> Outlook, Google Workspace -> Gmail).
const LEGACY_CREDENTIAL_TYPE_MAP: Record<string, string> = {
  m365: "Outlook",
  "microsoft 365": "Outlook",
  googleworkspace: "Gmail",
  // IMPORTANT NOTE: Studio model providers use snake_case values while the vault stores CamelCase.
  vertex_ai: "VertexAi",
};

const canonicalCredentialTypes = new Map(
  getDistinctVaultCredentialAppSelectOptions().map((option) => [
    option.value.toLowerCase(),
    option.value,
  ]),
);

/** Resolves a field's provider name to the vault credential type, in the app's casing. */
export const resolveVaultCredentialType = (query?: string): string | undefined => {
  if (!query) return undefined;

  const vaultType = LEGACY_CREDENTIAL_TYPE_MAP[query.toLowerCase()] ?? query;
  return canonicalCredentialTypes.get(vaultType.toLowerCase()) ?? vaultType;
};
