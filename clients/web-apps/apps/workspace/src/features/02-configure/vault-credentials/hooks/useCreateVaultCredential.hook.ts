import { useShowAlertHandler } from "@avplatform/ui/hooks";

type VaultCredentialCreateTarget = {
  entity: string;
  path: string;
};

const SPACE_CREDENTIAL_TARGET: VaultCredentialCreateTarget = {
  entity: "vault",
  path: "configure/vault",
};

const buildCreateCredentialUrl = (
  target: VaultCredentialCreateTarget,
  credentialType?: string,
): string => {
  const workspacePath = import.meta.env.VITE_WORKSPACE_PATH ?? "/workspace/";
  const params = new URLSearchParams({
    e: target.entity,
    ca: "create",
    rid: crypto.randomUUID(),
  });
  if (credentialType) params.set("app", credentialType);

  const createPath = `${workspacePath}${target.path}?${params.toString()}`;
  return new URL(createPath, window.location.href).toString();
};

/**
 * Opens a Vault create-credential form in a new tab, confirming first when the
 * browser blocks the tab and the current window has to be replaced.
 */
export const useCreateVaultCredential = (
  target: VaultCredentialCreateTarget = SPACE_CREDENTIAL_TARGET,
) => {
  const { showCustomAlertDialog } = useShowAlertHandler();

  const createVaultCredential = (credentialType?: string) => {
    const createCredentialUrl = buildCreateCredentialUrl(target, credentialType);

    if (window.open(createCredentialUrl, "_blank")) return;

    showCustomAlertDialog({
      title: "Open the Vault in this tab?",
      description:
        "The browser blocked the new tab. Opening the Vault here discards any unsaved changes.",
      confirmBtnText: "Open Vault",
      isDestructive: true,
      confirmActionFn: () => {
        window.location.href = createCredentialUrl;
      },
    });
  };

  return { createVaultCredential };
};
