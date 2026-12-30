import { IHttpResponse } from "@avplatform/ui/dtos";
import { axiosInstance } from "@avplatform/ui/lib";

import { getStudioSpaceHeaders } from "@/utils/space-headers";

import { VaultCredentialSelectDto } from "../dtos/vault-credential-select.dto";
import { resolveVaultCredentialType } from "../utils/vault-credential.util";

const baseAPIURL: string = `${import.meta.env.VITE_WORKSPACE_API_PATH}/vault-credential`;

const getVaultCredentialSelectOptions = (
  query?: string,
  flowId?: string,
  applicationAccess?: boolean,
) => {
  const credentialType = resolveVaultCredentialType(query);
  const queryURL = credentialType
    ? `option-to-select?type=${encodeURIComponent(credentialType)}`
    : `option-to-select`;

  return axiosInstance
    .get<IHttpResponse<VaultCredentialSelectDto[]>>(`${baseAPIURL}/${queryURL}`, {
      headers: getStudioSpaceHeaders(),
      params: { flowId: flowId || undefined, applicationAccess: applicationAccess || undefined },
    })
    .then((res) => res.data);
};

export { getVaultCredentialSelectOptions };
