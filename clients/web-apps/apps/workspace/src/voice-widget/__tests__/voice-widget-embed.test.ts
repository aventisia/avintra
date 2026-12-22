// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";

const embedSource = readFileSync(resolve(process.cwd(), "public/voice-widget-embed.js"), "utf8");

const jsonResponse = (payload: unknown, ok = true) => ({
  ok,
  json: async () => payload,
});

const flush = () => new Promise<void>((resolve) => window.setTimeout(resolve, 0));

type FrameWindow = { postMessage: ReturnType<typeof vi.fn> };

type MountedWidget = {
  launcher: HTMLButtonElement;
  panel: HTMLElement;
  open: () => { frame: HTMLIFrameElement; frameWindow: FrameWindow };
  sendFromFrame: (frameWindow: FrameWindow, data: Record<string, unknown>) => void;
};

const mountWidget = (attributes: Record<string, string> = {}) => {
  const script = document.createElement("script");
  script.setAttribute("data-avintra-voice-widget", "");
  script.setAttribute("src", "https://avintra.example.com/workspace/voice-widget-embed.js");
  const values = { "data-bff-url": "/api/avintra/voice", ...attributes };
  for (const [name, value] of Object.entries(values)) script.setAttribute(name, value);
  document.body.appendChild(script);
  new Function(embedSource)();
  if (!document.querySelector("[data-avintra-voice-widget-root]")) {
    document.dispatchEvent(new Event("DOMContentLoaded"));
  }
};

const getWidget = (): MountedWidget => {
  const host = document.querySelector("[data-avintra-voice-widget-root]") as HTMLElement | null;
  const shadow = host?.shadowRoot;
  if (!host || !shadow) throw new Error("widget did not mount");
  const launcher = shadow.querySelector(".launcher") as HTMLButtonElement;
  const panel = shadow.querySelector(".panel") as HTMLElement;
  const open = () => {
    launcher.click();
    const frames = panel.querySelectorAll("iframe");
    const frame = frames[frames.length - 1] as HTMLIFrameElement;
    const frameWindow: FrameWindow = { postMessage: vi.fn() };
    Object.defineProperty(frame, "contentWindow", { configurable: true, value: frameWindow });
    return { frame, frameWindow };
  };
  const sendFromFrame = (frameWindow: FrameWindow, data: Record<string, unknown>) => {
    window.dispatchEvent(
      new MessageEvent("message", {
        data: { type: "avintra-voice-widget:request", ...data },
        origin: "https://avintra.example.com",
        source: frameWindow as unknown as Window,
      }),
    );
  };
  return { launcher, panel, open, sendFromFrame };
};

const stubFetch = () => {
  const fetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
};

const sessionUrl = (path: string) => `${window.location.origin}/api/avintra/voice${path}`;

describe("voice widget embed script", () => {
  afterEach(() => {
    document.body.innerHTML = "";
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("refuses to mount when data-api-key is present", () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    mountWidget({ "data-api-key": "av-legacy" });
    expect(document.querySelector("[data-avintra-voice-widget-root]")).toBeNull();
    expect(error).toHaveBeenCalledWith(expect.stringContaining("data-api-key"));
  });

  it("refuses a missing or cross-origin data-bff-url", () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    mountWidget({ "data-bff-url": "" });
    expect(error).toHaveBeenCalledWith(expect.stringContaining("required"));
    document.body.innerHTML = "";
    mountWidget({ "data-bff-url": "https://evil.example/voice" });
    expect(error).toHaveBeenLastCalledWith(expect.stringContaining("same-origin"));
    expect(document.querySelector("[data-avintra-voice-widget-root]")).toBeNull();
  });

  it("forwards only string variables and returns the created session", async () => {
    mountWidget({ "data-variables": JSON.stringify({ plan: "pro", seats: 3, tag: "vip" }) });
    const fetchMock = stubFetch().mockResolvedValue(
      jsonResponse({ data: { conversationId: "conv-1" } }),
    );
    const widget = getWidget();
    const { frameWindow } = widget.open();
    widget.sendFromFrame(frameWindow, { id: "req-1", action: "createSession" });

    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    expect(fetchMock).toHaveBeenCalledWith(
      sessionUrl("/sessions"),
      expect.objectContaining({
        method: "POST",
        credentials: "same-origin",
        cache: "no-store",
        body: JSON.stringify({ variables: { plan: "pro", tag: "vip" } }),
      }),
    );
    await vi.waitFor(() =>
      expect(frameWindow.postMessage).toHaveBeenCalledWith(
        {
          type: "avintra-voice-widget:response",
          id: "req-1",
          ok: true,
          data: { conversationId: "conv-1" },
        },
        "https://avintra.example.com",
      ),
    );

    widget.launcher.click();
    await flush();
  });

  it("ends a created session when its create request is cancelled", async () => {
    let resolveCreate: (value: unknown) => void = () => {};
    const pendingCreate = new Promise((resolve) => {
      resolveCreate = resolve;
    });
    const fetchMock = stubFetch()
      .mockReturnValueOnce(pendingCreate)
      .mockResolvedValue(jsonResponse({ data: true }));
    mountWidget();
    const widget = getWidget();
    const { frameWindow } = widget.open();
    widget.sendFromFrame(frameWindow, { id: "req-1", action: "createSession" });
    widget.sendFromFrame(frameWindow, { id: "req-1", action: "cancelSession" });
    expect(fetchMock).toHaveBeenCalledTimes(1);

    resolveCreate(jsonResponse({ data: { conversationId: "conv-cancelled" } }));
    await flush();
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(fetchMock).toHaveBeenLastCalledWith(
      sessionUrl("/sessions/conv-cancelled/end"),
      expect.objectContaining({ method: "POST", keepalive: true }),
    );
    expect(frameWindow.postMessage).not.toHaveBeenCalledWith(
      expect.objectContaining({ type: "avintra-voice-widget:response", ok: true }),
      expect.anything(),
    );
  });

  it("ends a stale create reply without losing the current session", async () => {
    let resolveFirst: (value: unknown) => void = () => {};
    const firstRequest = new Promise((resolve) => {
      resolveFirst = resolve;
    });
    const fetchMock = stubFetch()
      .mockReturnValueOnce(firstRequest)
      .mockResolvedValueOnce(jsonResponse({ data: { conversationId: "conv-2" } }))
      .mockResolvedValue(jsonResponse({ data: true }));
    mountWidget();
    const widget = getWidget();
    const firstFrame = widget.open();
    widget.sendFromFrame(firstFrame.frameWindow, { id: "req-a", action: "createSession" });
    widget.sendFromFrame(firstFrame.frameWindow, { id: "req-a", action: "cancelSession" });
    widget.launcher.click();
    const secondFrame = widget.open();
    widget.sendFromFrame(secondFrame.frameWindow, { id: "req-b", action: "createSession" });
    await flush();
    expect(fetchMock).toHaveBeenCalledTimes(2);

    resolveFirst(jsonResponse({ data: { conversationId: "conv-1" } }));
    await flush();
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(fetchMock.mock.calls[2][0]).toBe(sessionUrl("/sessions/conv-1/end"));

    widget.launcher.click();
    await flush();
    expect(fetchMock.mock.calls[3][0]).toBe(sessionUrl("/sessions/conv-2/end"));
  });

  it("ends the active session on close and on pagehide", async () => {
    const fetchMock = stubFetch()
      .mockResolvedValueOnce(jsonResponse({ data: { conversationId: "conv-close" } }))
      .mockResolvedValue(jsonResponse({ data: true }));
    mountWidget();
    const widget = getWidget();
    const firstFrame = widget.open();
    widget.sendFromFrame(firstFrame.frameWindow, { id: "req-1", action: "createSession" });
    await flush();
    widget.launcher.click();
    await flush();
    expect(fetchMock.mock.calls[1][0]).toBe(sessionUrl("/sessions/conv-close/end"));

    fetchMock.mockResolvedValueOnce(jsonResponse({ data: { conversationId: "conv-hide" } }));
    const secondFrame = widget.open();
    widget.sendFromFrame(secondFrame.frameWindow, { id: "req-2", action: "createSession" });
    await flush();
    window.dispatchEvent(new Event("pagehide"));
    await flush();
    expect(fetchMock.mock.calls[3][0]).toBe(sessionUrl("/sessions/conv-hide/end"));
  });
});
