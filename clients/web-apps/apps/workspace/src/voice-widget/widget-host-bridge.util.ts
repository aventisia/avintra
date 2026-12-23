import type { VoiceSessionResponse } from "@avplatform/voice-client";

const REQUEST_TYPE = "avintra-voice-widget:request";
const RESPONSE_TYPE = "avintra-voice-widget:response";
const CREATE_TIMEOUT_MS = 30_000;
const END_TIMEOUT_MS = 10_000;

type HostRequestAction = "createSession" | "endSession" | "cancelSession";

type HostResponse = {
  type: typeof RESPONSE_TYPE;
  id: string;
  ok: boolean;
  data?: unknown;
  error?: string;
};

type PendingRequest = {
  hostOrigin: string;
  timeout: number;
  resolve: (data: unknown) => void;
  reject: (error: Error) => void;
};

const pendingRequests = new Map<string, PendingRequest>();
let nextRequestId = 0;
let listening = false;

const postToParent = (hostOrigin: string, message: unknown): boolean => {
  try {
    window.parent.postMessage(message, hostOrigin);
    return true;
  } catch {
    return false;
  }
};

const handleResponse = (event: MessageEvent) => {
  if (event.source !== window.parent) return;
  const data = event.data as Partial<HostResponse> | null;
  if (!data || data.type !== RESPONSE_TYPE || typeof data.id !== "string") return;
  const pending = pendingRequests.get(data.id);
  if (!pending || event.origin !== pending.hostOrigin) return;

  pendingRequests.delete(data.id);
  window.clearTimeout(pending.timeout);
  if (data.ok) {
    pending.resolve(data.data);
    return;
  }
  pending.reject(
    new Error(
      typeof data.error === "string" && data.error
        ? data.error
        : "The voice session request failed.",
    ),
  );
};

const ensureListener = () => {
  if (listening) return;
  listening = true;
  window.addEventListener("message", handleResponse);
};

const requestHost = <T>(
  hostOrigin: string,
  action: HostRequestAction,
  conversationId: string | undefined,
  timeoutMs: number,
  signal?: AbortSignal,
): Promise<T> =>
  new Promise<T>((resolve, reject) => {
    if (window.parent === window) {
      reject(new Error("This voice widget must be embedded on a host page."));
      return;
    }
    if (signal?.aborted) {
      reject(new Error("The voice session request was cancelled."));
      return;
    }

    ensureListener();
    const id = `${Date.now()}-${++nextRequestId}`;

    const cancel = () => {
      const pending = pendingRequests.get(id);
      if (!pending) return;
      pendingRequests.delete(id);
      window.clearTimeout(pending.timeout);
      postToParent(hostOrigin, { type: REQUEST_TYPE, id, action: "cancelSession" });
      reject(new Error("The voice session request was cancelled."));
    };

    const timeout = window.setTimeout(() => {
      const pending = pendingRequests.get(id);
      if (!pending) return;
      pendingRequests.delete(id);
      signal?.removeEventListener("abort", cancel);
      postToParent(hostOrigin, { type: REQUEST_TYPE, id, action: "cancelSession" });
      reject(new Error("The voice assistant did not respond."));
    }, timeoutMs);

    pendingRequests.set(id, {
      hostOrigin,
      timeout,
      resolve: (data) => {
        signal?.removeEventListener("abort", cancel);
        resolve(data as T);
      },
      reject: (error) => {
        signal?.removeEventListener("abort", cancel);
        reject(error);
      },
    });

    if (signal) signal.addEventListener("abort", cancel, { once: true });

    if (
      !postToParent(hostOrigin, {
        type: REQUEST_TYPE,
        id,
        action,
        conversationId,
      })
    ) {
      pendingRequests.delete(id);
      window.clearTimeout(timeout);
      signal?.removeEventListener("abort", cancel);
      reject(new Error("The voice assistant could not reach the host page."));
    }
  });

/** Requests one anonymous widget session through the host page's BFF. */
export const createWidgetVoiceSession = (
  hostOrigin: string,
  signal: AbortSignal,
): Promise<VoiceSessionResponse> =>
  requestHost<VoiceSessionResponse>(
    hostOrigin,
    "createSession",
    undefined,
    CREATE_TIMEOUT_MS,
    signal,
  );

/** Ends a widget session through the host page's BFF. */
export const endWidgetVoiceSession = (
  hostOrigin: string,
  conversationId: string,
): Promise<boolean> =>
  requestHost<boolean>(hostOrigin, "endSession", conversationId, END_TIMEOUT_MS);
