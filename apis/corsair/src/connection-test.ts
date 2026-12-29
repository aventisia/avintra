import { ApiError } from "corsair/http";

export type ConnectionTestResult = {
  status: "Connected" | "Failed" | "Expired" | "NotTestable" | "Unknown";
  reason?: string;
};

/** Read-only calls that fail for a bad API key, per plugin. */
export const KEY_CHECK_ACTIONS: Record<string, string> = {
  openai: "models.list",
};

/**
 * IMPORTANT NOTE: "connected" from Corsair only means something is stored. It
 * proves access for OAuth (tokens were issued), never for a typed API key.
 */
export async function testConnection(options: {
  state: string;
  isOAuth: boolean;
  checkKey?: () => Promise<unknown>;
}): Promise<ConnectionTestResult> {
  const { state, isOAuth, checkKey } = options;
  if (state === "expired") return { status: "Expired", reason: "Credential expired." };
  if (state !== "connected") {
    return { status: "NotTestable", reason: "No safe provider health check is configured." };
  }
  if (isOAuth) return { status: "Connected" };
  if (!checkKey) {
    return { status: "NotTestable", reason: "The key is saved but was not checked with the provider." };
  }
  try {
    await checkKey();
    return { status: "Connected" };
  } catch (err) {
    if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
      return { status: "Failed", reason: "The provider rejected this key or its permissions." };
    }
    return { status: "Unknown", reason: "Could not reach the provider to check the key." };
  }
}
