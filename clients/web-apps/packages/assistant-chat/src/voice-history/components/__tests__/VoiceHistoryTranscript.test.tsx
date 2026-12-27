// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { VoiceHistoryItem } from "../../voice-history.type";
import { VoiceHistoryTranscript } from "../VoiceHistoryTranscript";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

vi.mock("@avplatform/ui/lib", () => ({
  cn: (...values: Array<string | false | null | undefined>) => values.filter(Boolean).join(" "),
}));
vi.mock("../../../components/chat-tool-call", () => ({ ChatToolCall: () => null }));

const at = "2026-12-09T10:00:00.000Z";

const items: VoiceHistoryItem[] = [
  {
    kind: "message",
    id: "caller",
    speaker: "caller",
    text: "I need a person.",
    createdAt: at,
    elapsedMs: 1_000,
  },
  {
    kind: "message",
    id: "human",
    speaker: "human",
    text: "I can take it from here.",
    createdAt: at,
    elapsedMs: 2_000,
  },
  {
    kind: "message",
    id: "agent",
    speaker: "agent",
    text: "Anything else?",
    agent: {
      id: "agent-1",
      name: "Support Agent",
      versionId: "v1",
      role: "primary",
      depth: 0,
    },
    createdAt: at,
    elapsedMs: 3_000,
  },
];

const render = async () => {
  const container = document.body.appendChild(document.createElement("div"));
  await act(async () => createRoot(container).render(<VoiceHistoryTranscript items={items} />));
  return container;
};

const messageButton = (container: HTMLElement, text: string) => {
  const button = [...container.querySelectorAll("button")].find((candidate) =>
    candidate.textContent?.includes(text),
  );
  if (!button) throw new Error(`No message button containing ${text}`);
  return button;
};

describe("VoiceHistoryTranscript", () => {
  afterEach(() => document.body.replaceChildren());

  it("puts caller messages on the right and labels human executive messages on the left", async () => {
    const container = await render();

    const caller = messageButton(container, "I need a person.");
    const human = messageButton(container, "I can take it from here.");
    const agent = messageButton(container, "Anything else?");

    expect(caller.parentElement?.className).toContain("items-end");
    expect(human.parentElement?.className).toContain("items-start");
    expect(agent.parentElement?.className).toContain("w-full");

    expect(human.parentElement?.textContent).toContain("Human executive");
    expect(caller.parentElement?.textContent).not.toContain("Human executive");
    expect(agent.parentElement?.textContent).toContain("Support Agent");

    expect(human.className).toContain("rounded-tl-md");
    expect(human.className).not.toBe(caller.className);
  });
});
