import { IHttpResponse } from "@avplatform/ui/dtos";
import { axiosInstance } from "@avplatform/ui/lib";

import { getStudioSpaceHeaders } from "@/utils/space-headers";

import { VaultCredentialSelectDto } from "../dtos/vault-credential-select.dto";

const baseAPIURL: string = `${import.meta.env.VITE_WORKSPACE_API_PATH}/vault-credential`;

// IMPORTANT NOTE: in-house connector configs still name their credential field
// __CredentialName__M365, while the vault stores one flat type per service. The
// generic M365 file connector has no service segment and falls back to Excel.
const IN_HOUSE_CREDENTIAL_TYPES: Record<string, string> = {
  Excel: "Excel",
  Outlook: "Outlook",
  SharePoint: "Sharepoint",
};

const getVaultCredentialSelectOptions = (query?: string, nodeUniqueName?: string) => {
  const family = nodeUniqueName?.split("/")[1] ?? "";
  const credentialType = query === "M365" ? (IN_HOUSE_CREDENTIAL_TYPES[family] ?? "Excel") : query;
  // Build URL with optional query
  const queryURL = credentialType ? `option-to-select?type=${credentialType}` : `option-to-select`;

  return axiosInstance
    .get<IHttpResponse<VaultCredentialSelectDto[]>>(`${baseAPIURL}/${queryURL}`, {
      headers: getStudioSpaceHeaders(),
    })
    .then((res) => res.data);
};

export { getVaultCredentialSelectOptions };
