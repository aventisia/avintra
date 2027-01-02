// @vitest-environment jsdom
import { type ButtonHTMLAttributes, act } from "react";
import { createRoot } from "react-dom/client";
import { describe, expect, it, vi } from "vitest";

import { ChatBuildContext, type ChatBuildHost } from "../../constants/chat-build.constant";
import { parseBlueprint } from "../../utils/chat-intent.util";
import { ChatBlueprintCreate } from "../ChatBlueprintCreate";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const { append } = vi.hoisted(() => ({ append: vi.fn() }));

const data = { type: "automation", title: "Daily check", steps: [{ title: "Wait" }] };
const state = {
  message: { id: "m1" },
  thread: {
    isRunning: false,
    messages: [
      {
        id: "m1",
        role: "assistant",
        content: [{ type: "text", text: `\`\`\`blueprint\n${JSON.stringify(data)}\n\`\`\`` }],
      },
    ],
  },
};

vi.mock("@avplatform/ui/buttons", () => ({
  Button: ({ size, ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { size?: string }) => (
    <button data-size={size} {...props} />
  ),
}));
vi.mock("@assistant-ui/react", () => ({
  useAui: () => ({ thread: () => ({ append }) }),
  useAuiState: (select: (value: typeof state) => unknown) => select(state),
}));

const render = async (host: ChatBuildHost | null, blueprint = data) => {
  const container = document.createElement("div");
  await act(async () =>
    createRoot(container).render(
      <ChatBuildContext.Provider value={host}>
        <ChatBlueprintCreate blueprint={parseBlueprint(blueprint)!} />
      </ChatBuildContext.Provider>,
    ),
  );
  return container;
};

const Result = () => null;

describe("ChatBlueprintCreate", () => {
  it("shows nothing in a chat that cannot create, and nothing runs before the click", async () => {
    expect((await render(null)).textContent).toBe("");
    await render({ canCreate: true, Result });
    expect(append).not.toHaveBeenCalled();
  });

  it("sends the shown plan with the click", async () => {
    const container = await render({ canCreate: true, Result });
    await act(async () => container.querySelector("button")!.click());

    expect(append).toHaveBeenCalledWith({
      role: "user",
      content: [{ type: "text", text: "Create this automation: Daily check" }],
      runConfig: { custom: { buildBlueprint: JSON.stringify(parseBlueprint(data)) } },
    });
  });

  it("says why instead of offering a button", async () => {
    const container = await render({ canCreate: false, notice: "Not for you.", Result });

    expect(container.querySelector("button")).toBeNull();
    expect(container.textContent).toBe("Not for you.");
  });
});
