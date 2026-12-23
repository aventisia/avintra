import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

type MessageListener = (event: MessageEvent) => void;

const installWindow = (standalone = false) => {
  const listeners: MessageListener[] = [];
  const postMessage = vi.fn();
  const fakeWindow: Record<string, unknown> = {
    addEventListener: (type: string, listener: MessageListener) => {
      if (type === "message") listeners.push(listener);
    },
    setTimeout: (handler: () => void, timeout: number) =>
      globalThis.setTimeout(handler, timeout) as unknown as number,
    clearTimeout: (id: number) =>
      globalThis.clearTimeout(id as unknown as ReturnType<typeof globalThis.setTimeout>),
  };
  fakeWindow.parent = standalone ? fakeWindow : { postMessage };
  vi.stubGlobal("window", fakeWindow);
  return { fakeWindow, listeners, postMessage };
};

const dispatchResponse = (
  fakeWindow: Record<string, unknown>,
  listeners: MessageListener[],
  origin: string,
  data: unknown,
) => {
  listeners[0]({
    origin,
    source: fakeWindow.parent,
    data,
  } as MessageEvent);
};

describe("widget host bridge", () => {
  beforeEach(() => {
    vi.resetModules();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it("creates a session through the host page and ignores wrong-origin responses", async () => {
    const { fakeWindow, listeners, postMessage } = installWindow();
    const { createWidgetVoiceSession } = await import("../widget-host-bridge.util");
    const promise = createWidgetVoiceSession(
      "https://shop.example.com",
      new AbortController().signal,
    );

    expect(postMessage).toHaveBeenCalledWith(
      expect.objectContaining({
        type: "avintra-voice-widget:request",
        action: "createSession",
      }),
      "https://shop.example.com",
    );
    const request = postMessage.mock.calls[0][0] as { id: string };
    const response = {
      type: "avintra-voice-widget:response",
      id: request.id,
      ok: true,
      data: { conversationId: "conversation-1" },
    };

    let settled = false;
    void promise.then(() => {
      settled = true;
    });
    dispatchResponse(fakeWindow, listeners, "https://evil.example", response);
    await Promise.resolve();
    expect(settled).toBe(false);

    dispatchResponse(fakeWindow, listeners, "https://shop.example.com", response);
    await expect(promise).resolves.toEqual({ conversationId: "conversation-1" });
  });

  it("ends a session through the host page", async () => {
    const { fakeWindow, listeners, postMessage } = installWindow();
    const { endWidgetVoiceSession } = await import("../widget-host-bridge.util");
    const promise = endWidgetVoiceSession("https://shop.example.com", "conversation-1");

    const request = postMessage.mock.calls[0][0] as { id: string };
    expect(request).toMatchObject({
      action: "endSession",
      conversationId: "conversation-1",
    });
    dispatchResponse(fakeWindow, listeners, "https://shop.example.com", {
      type: "avintra-voice-widget:response",
      id: request.id,
      ok: true,
      data: true,
    });

    await expect(promise).resolves.toBe(true);
  });

  it("surfaces the host error message", async () => {
    const { fakeWindow, listeners, postMessage } = installWindow();
    const { createWidgetVoiceSession } = await import("../widget-host-bridge.util");
    const promise = createWidgetVoiceSession(
      "https://shop.example.com",
      new AbortController().signal,
    );
    const request = postMessage.mock.calls[0][0] as { id: string };
    dispatchResponse(fakeWindow, listeners, "https://shop.example.com", {
      type: "avintra-voice-widget:response",
      id: request.id,
      ok: false,
      error: "This widget has reached its session limit.",
    });

    await expect(promise).rejects.toThrow("This widget has reached its session limit.");
  });

  it("rejects a standalone iframe", async () => {
    installWindow(true);
    const { createWidgetVoiceSession } = await import("../widget-host-bridge.util");

    await expect(
      createWidgetVoiceSession("https://shop.example.com", new AbortController().signal),
    ).rejects.toThrow("embedded on a host page");
  });

  it("cancels an in-flight create request when the signal aborts", async () => {
    const { postMessage } = installWindow();
    const { createWidgetVoiceSession } = await import("../widget-host-bridge.util");
    const controller = new AbortController();
    const promise = createWidgetVoiceSession("https://shop.example.com", controller.signal);
    const request = postMessage.mock.calls[0][0] as { id: string };
    const expectation = expect(promise).rejects.toThrow("cancelled");

    controller.abort();

    await expectation;
    expect(postMessage).toHaveBeenLastCalledWith(
      expect.objectContaining({ action: "cancelSession", id: request.id }),
      "https://shop.example.com",
    );
  });
});
