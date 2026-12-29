// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { describe, expect, it, vi } from "vitest";

import { ChatFileContext, type ChatFileHandlers } from "../../constants/chat-file.constant";
import { ChatSandboxFiles } from "../ChatSandboxFiles";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let message: unknown;

vi.mock("@assistant-ui/react", () => ({
  useAuiState: (select: (state: { message: unknown }) => unknown) => select({ message }),
}));
vi.mock("../ChatFileCard", () => ({ ChatFileCard: () => null }));

const refreshesFor = async (status: string, part: Record<string, unknown>) => {
  message = {
    status: { type: status },
    content: [{ type: "tool-call", toolName: "save_automation", ...part }],
  };
  const refreshStoredFiles = vi.fn();
  const root = createRoot(document.createElement("div"));
  await act(async () =>
    root.render(
      <ChatFileContext.Provider value={{ refreshStoredFiles } as unknown as ChatFileHandlers}>
        <ChatSandboxFiles />
      </ChatFileContext.Provider>,
    ),
  );
  act(() => root.unmount());
  return refreshStoredFiles.mock.calls.length;
};

describe("ChatSandboxFiles after saving an automation", () => {
  // A live approval resume never puts the result on the approved call.
  it("refreshes once the reply with an approved save finishes", async () => {
    expect(await refreshesFor("complete", { approval: { approved: true } })).toBe(1);
  });

  it("waits while the approved save is still running", async () => {
    expect(await refreshesFor("running", { approval: { approved: true } })).toBe(0);
  });

  it("does nothing for a denied or unanswered save", async () => {
    expect(await refreshesFor("complete", { approval: { approved: false } })).toBe(0);
    expect(await refreshesFor("requires-action", { approval: {} })).toBe(0);
  });

  it("refreshes when the result is on the call, as in a reloaded chat", async () => {
    expect(await refreshesFor("complete", { result: "{}" })).toBe(1);
  });
});
