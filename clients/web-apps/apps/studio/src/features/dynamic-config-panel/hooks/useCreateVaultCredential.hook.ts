import { useShowAlertHandler } from "@avplatform/ui/hooks";

const buildCreateCredentialUrl = (appType?: string): string => {
  const workspacePath = import.meta.env.VITE_WORKSPACE_PATH ?? "/workspace/";
  const params = new URLSearchParams({
    e: "vault",
    ca: "create",
    rid: crypto.randomUUID(),
  });
  if (appType) params.set("app", appType);

  const createPath = `${workspacePath}configure/vault?${params.toString()}`;
  return new URL(createPath, window.location.href).toString();
};

const isTauriRuntime = (): boolean => {
  // IMPORTANT NOTE: Tauri v2 injects __TAURI_INTERNALS__; the legacy "isTauri" window flag is never set.
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
};

const tryOpenInNewWindow = (url: string): boolean => {
  try {
    return Boolean(window.open(url, "_blank"));
  } catch {
    return false;
  }
};

/**
 * Opens the Vault create-credential form, confirming first when it has to replace
 * the current Studio window.
 */
export const useCreateVaultCredential = () => {
  const { showCustomAlertDialog } = useShowAlertHandler();

  const createVaultCredential = (appType?: string) => {
    const createCredentialUrl = buildCreateCredentialUrl(appType);

    if (!isTauriRuntime() && tryOpenInNewWindow(createCredentialUrl)) return;

    showCustomAlertDialog({
      title: "Leave this flow?",
      description:
        "Creating a credential opens the Workspace in this window. Any unsaved changes on the canvas will be lost.",
      confirmBtnText: "Leave flow",
      isDestructive: false,
      confirmActionFn: () => {
        window.location.href = createCredentialUrl;
      },
    });
  };

  return { createVaultCredential };
};
