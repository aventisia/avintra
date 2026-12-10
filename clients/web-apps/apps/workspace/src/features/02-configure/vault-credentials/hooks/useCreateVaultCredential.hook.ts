import { useShowAlertHandler } from "@avplatform/ui/hooks";

const buildCreateCredentialUrl = (credentialType?: string): string => {
  const workspacePath = import.meta.env.VITE_WORKSPACE_PATH ?? "/workspace/";
  const params = new URLSearchParams({
    e: "vault",
    ca: "create",
    rid: crypto.randomUUID(),
  });
  if (credentialType) params.set("app", credentialType);

  const createPath = `${workspacePath}configure/vault?${params.toString()}`;
  return new URL(createPath, window.location.href).toString();
};

/**
 * Opens the Vault create-credential form in a new tab, confirming first when the
 * browser blocks the tab and the current window has to be replaced.
 */
export const useCreateVaultCredential = () => {
  const { showCustomAlertDialog } = useShowAlertHandler();

  const createVaultCredential = (credentialType?: string) => {
    const createCredentialUrl = buildCreateCredentialUrl(credentialType);

    if (window.open(createCredentialUrl, "_blank")) return;

    showCustomAlertDialog({
      title: "Open the Vault in this tab?",
      description:
        "The browser blocked the new tab. Opening the Vault here discards any unsaved changes in this dialog.",
      confirmBtnText: "Open Vault",
      isDestructive: true,
      confirmActionFn: () => {
        window.location.href = createCredentialUrl;
      },
    });
  };

  return { createVaultCredential };
};
