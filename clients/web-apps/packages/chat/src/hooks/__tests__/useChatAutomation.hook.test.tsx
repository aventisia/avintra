// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { describe, expect, it, vi } from "vitest";

import { type ChatAutomation, type ChatAutomationRun } from "../../types/chat-automation.type.ee";
import { type ChatSessionHost } from "../../types/chat-session-host.type";
import { useChatAutomation } from "../useChatAutomation.hook.ee";

vi.mock("@avplatform/ui/utils", () => ({ getMutationErrorMessage: () => "refused" }));

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const automation: ChatAutomation = {
  id: "auto-1",
  files: [{ name: "report.html", outputName: "report.html" }],
  sources: [],
  latestRun: {
    ranAt: "2026-01-01T00:00:00Z",
    durationMs: 1,
    stdout: "",
    files: [{ outputName: "report.html", contentType: "text/html", sizeBytes: 1 }],
  },
};

const render = async (status: ChatAutomationRun["status"], fileName = "Report.html") => {
  const run = vi.fn(async () => ({
    status,
    error: null,
    stdout: "",
    durationMs: 1,
    automation,
  }));
  const host = {
    automations: {
      list: vi.fn(async () => [automation]),
      run,
      runFile: vi.fn(async () => ({
        name: "report.html",
        contentType: "text/html",
        sizeBytes: 1,
        blobPath: "data:text/html;base64,eA==",
      })),
    },
  } as unknown as ChatSessionHost;
  let value!: ReturnType<typeof useChatAutomation>;
  const Probe = () => {
    value = useChatAutomation(host, { id: "file-1", conversationId: "c-1", name: fileName });
    return null;
  };
  const client = new QueryClient();
  const root = createRoot(document.createElement("div"));
  const settle = () => act(() => new Promise<void>((resolve) => setTimeout(resolve, 20)));
  await act(async () =>
    root.render(
      <QueryClientProvider client={client}>
        <Probe />
      </QueryClientProvider>,
    ),
  );
  await settle();
  return { value: () => value, host, settle };
};

describe("useChatAutomation", () => {
  it("offers nothing for a file without an automation", async () => {
    const probe = await render("succeeded", "other.html");
    expect(probe.value().bar).toBeFalsy();
  });

  it("shows the Latest run beside the saved file after a successful run", async () => {
    const probe = await render("succeeded");
    expect(probe.value().isShowingRun).toBe(false);
    await act(async () => probe.value().bar!.onRun());
    await probe.settle();
    expect(probe.value().runFile?.url).toBe("data:text/html;base64,eA==");
  });

  it("stays on the saved file after a failed run", async () => {
    const probe = await render("failed");
    await act(async () => probe.value().bar!.onRun());
    await probe.settle();
    expect(probe.value().isShowingRun).toBe(false);
    expect(probe.value().bar!.result?.status).toBe("failed");
  });
});
