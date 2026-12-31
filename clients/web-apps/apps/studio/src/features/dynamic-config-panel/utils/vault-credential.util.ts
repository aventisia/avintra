// IMPORTANT NOTE: in-house connector configs still name their credential field
// __CredentialName__M365, while the vault stores one flat type per service. The
// generic M365 file connector has no service segment and falls back to Excel.
const IN_HOUSE_CREDENTIAL_TYPES: Record<string, string> = {
  Excel: "Excel",
  Outlook: "Outlook",
  SharePoint: "Sharepoint",
};

/** Tells whether a Studio credential field needs application access rather than a signed-in person. */
export const isApplicationAccessField = (query: string | undefined): boolean => query === "M365";

/** Resolves the vault credential type a Studio credential field lists. */
export const resolveVaultCredentialType = (
  query: string | undefined,
  nodeUniqueName?: string,
): string | undefined => {
  if (!isApplicationAccessField(query)) return query;

  const family = nodeUniqueName?.split("/")[1] ?? "";
  return IN_HOUSE_CREDENTIAL_TYPES[family] ?? "Excel";
};
