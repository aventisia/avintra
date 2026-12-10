import { IHttpResponse } from "@avplatform/ui/dtos";

import { axiosInstance } from "@/react-toolkit/lib/axios-instance";
import { getConfigHeaders as getSpaceHeaders } from "@/utils/space-headers";

import { VaultCredentialSelectDto } from "../dtos/vault-credential-select.dto";
import { resolveVaultCredentialType } from "../utils/vault-credential-type.util";

const baseAPIURL: string = `${import.meta.env.VITE_WORKSPACE_API_PATH}/vault-credential`;

/** Lists the vault credentials of one app type. */
const getVaultCredentialSelectOptions = (query?: string) => {
  const credentialType = resolveVaultCredentialType(query);
  const queryURL = credentialType
    ? `option-to-select?type=${encodeURIComponent(credentialType)}`
    : `option-to-select`;

  return axiosInstance
    .get<IHttpResponse<VaultCredentialSelectDto[]>>(`${baseAPIURL}/${queryURL}`, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

export { getVaultCredentialSelectOptions };
