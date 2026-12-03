import { type DialogCrudAction } from "@avplatform/ui/types";

import { VaultCredentialScopeProvider } from "../../contexts/vault-credential-scope.context";
import { VaultCredentialCrudDialogContent } from "./VaultCredentialCrudDialogContent";

type PlatformVaultCredentialCrudDialogContentProps = {
  crudAction: DialogCrudAction;
  rowId: string;
};

export const PlatformVaultCredentialCrudDialogContent = (
  props: PlatformVaultCredentialCrudDialogContentProps,
) => (
  <VaultCredentialScopeProvider scope="platform">
    <VaultCredentialCrudDialogContent {...props} />
  </VaultCredentialScopeProvider>
);
