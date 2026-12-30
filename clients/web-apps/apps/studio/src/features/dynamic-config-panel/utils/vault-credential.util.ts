import { PROVIDER_BRAND_ICONS } from "@/utils/provider-brand-icons.util";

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

const CREDENTIAL_TYPE_BRAND_ICONS: Record<string, string> = {
  ...PROVIDER_BRAND_ICONS,
  azure: "/brand-img/azure.svg",
  vertex_ai: "/brand-img/gemini.svg",
  xai: "/brand-img/xai.svg",
  bedrock: "/brand-img/aws.svg",
  mistral: "/brand-img/mistralai.png",
  excel: "/assets/Excel.svg",
  outlook: "/assets/Outlook.svg",
  sharepoint: "/brand-img/sharepoint.png",
};

/** Returns the Studio brand icon path for a vault credential type. */
export const getVaultCredentialBrandIcon = (type?: string | null): string | undefined =>
  type ? CREDENTIAL_TYPE_BRAND_ICONS[type.toLowerCase()] : undefined;
