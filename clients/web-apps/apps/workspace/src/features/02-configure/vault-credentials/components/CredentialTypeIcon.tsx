import { getVaultCredentialAppIcon } from "@avplatform/ui/vault-credential-icons";
import { KeyIcon } from "@phosphor-icons/react";

import { BrandIcon } from "@/components/brand-icon/BrandIcon";

/** The icon the vault list shows for a credential of this type. */
export const CredentialTypeIcon = ({ type }: { type?: string }) => {
  const iconPath = getVaultCredentialAppIcon(type);
  return iconPath ? (
    <BrandIcon iconPath={iconPath} className="size-4 shrink-0 dark:p-0.5" />
  ) : (
    <KeyIcon className="size-4 shrink-0 text-muted-foreground" />
  );
};
