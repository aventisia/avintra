// @vitest-environment jsdom
import { type ReactNode, act, createRef } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { normalizeVoiceHistory } from "../../voice-history-adapter.util";
import type { VoiceHistoryAnalysis, VoiceHistoryMessageRow } from "../../voice-history.type";
import { VoiceCallDetail } from "../VoiceCallDetail";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

vi.mock("@avplatform/ui/lib", () => ({
  cn: (...values: Array<string | false | null | undefined>) => values.filter(Boolean).join(" "),
}));
vi.mock("@avplatform/ui/badge", () => ({
  Badge: ({ children }: { children: ReactNode }) => <div>{children}</div>,
}));
vi.mock("@avplatform/ui/scroll", () => ({
  ScrollArea: ({ children }: { children: ReactNode }) => <div>{children}</div>,
}));
vi.mock("../../../components/chat-tool-call", () => ({ ChatToolCall: () => null }));

const at = (seconds: number) => new Date(Date.UTC(2026, 11, 9, 10, 0, seconds)).toISOString();

const row = (id: string, seconds: number, content: string): VoiceHistoryMessageRow => ({
  id,
  role: "User",
  content,
  createdOn: at(seconds),
});

const viewOf = (rows: VoiceHistoryMessageRow[]) =>
  normalizeVoiceHistory({ id: "conv-1", status: "Active", createdOn: at(0) }, null, rows);

const click = async (container: HTMLElement, region: string, text: string) => {
  const button = [...container.querySelectorAll(`[aria-label="${region}"] button`)].find(
    (candidate) => candidate.textContent?.includes(text),
  );
  if (!button) throw new Error(`No ${text} button in ${region}`);
  await act(async () => button.dispatchEvent(new MouseEvent("click", { bubbles: true })));
};

describe("VoiceCallDetail", () => {
  const scrollIntoView = vi.fn();
  const play = vi.spyOn(HTMLMediaElement.prototype, "play");

  beforeEach(() => {
    Element.prototype.scrollIntoView = scrollIntoView;
  });

  afterEach(() => {
    document.body.replaceChildren();
    vi.clearAllMocks();
  });

  it("scrolls and seeks to a selected event, and keeps it through a live refresh", async () => {
    const audioRef = createRef<HTMLAudioElement>();
    const container = document.body.appendChild(document.createElement("div"));
    const root = createRoot(container);
    const render = (rows: VoiceHistoryMessageRow[]) =>
      act(async () =>
        root.render(
          <VoiceCallDetail
            conversationId="conv-1"
            view={viewOf(rows)}
            session={null}
            audioRef={audioRef}
            recordingStartedAt={at(2)}
            recording={<audio ref={audioRef} />}
          />,
        ),
      );

    const rows = [row("m1", 5, "first words"), row("m2", 12, "second words")];
    await render(rows);
    await click(container, "Call details", "Events");
    await click(container, "Call details", "12.0s");

    expect(scrollIntoView).toHaveBeenCalledTimes(1);
    expect(audioRef.current?.currentTime).toBe(10);
    expect(play).not.toHaveBeenCalled();

    await render([...rows, row("m3", 20, "third words")]);
    expect(container.textContent).toContain("third words");
    expect(scrollIntoView).toHaveBeenCalledTimes(1);

    await click(container, "Call details", "Back to Events");
    expect(container.querySelector('[role="tab"][aria-selected="true"]')?.textContent).toBe(
      "Events",
    );
  });

  it("shows the analysis from pending to results, and why a call has none", async () => {
    const container = document.body.appendChild(document.createElement("div"));
    const root = createRoot(container);
    const render = (analysis: VoiceHistoryAnalysis | null) =>
      act(async () =>
        root.render(
          <VoiceCallDetail
            conversationId="conv-1"
            view={normalizeVoiceHistory(
              { id: "conv-1", status: "Completed", createdOn: at(0), analysis },
              null,
              [],
            )}
            session={null}
            audioRef={createRef<HTMLAudioElement>()}
            recording={null}
          />,
        ),
      );
    const text = () => container.querySelector('[aria-label="Call details"]')?.textContent ?? "";

    await render(null);
    expect(text()).not.toContain("Analysis");

    await render({ status: "pending" });
    expect(text()).toContain("Analyzing…");

    await render({
      status: "completed",
      summary: "<b>Asked</b> about an order.",
      resolution: "not_resolved",
      followUps: [],
      criteria: [{ name: "Order found", result: "met", reason: "The agent read it out." }],
      fields: [
        { name: "City", value: null },
        { name: "Order", value: "42" },
      ],
      model: "gpt-5-mini",
      inputTokens: 1200,
      outputTokens: 80,
    });
    for (const shown of [
      "Summary<b>Asked</b> about an order.",
      "ResolutionNot resolved",
      "Follow-upsNone",
      "Success criteriaOrder foundMetThe agent read it out.",
      "Custom fieldsCityNot mentioned",
      "Order42",
      "Analyzed by gpt-5-mini · 1,200 input tokens · 80 output tokens",
      "Token usageNot recorded",
    ])
      expect(text()).toContain(shown);
    expect(text()).not.toContain("Customer satisfaction");
    expect(text()).not.toContain("Unanswered questions");

    await act(async () =>
      root.render(
        <VoiceCallDetail
          conversationId="conv-1"
          view={normalizeVoiceHistory(
            { id: "conv-1", status: "Completed", createdOn: at(0) },
            null,
            ["gpt-5", "gpt-5-mini"].map((model_name, index) => ({
              id: model_name,
              role: "Assistant",
              content: "Hello",
              createdOn: at(index),
              metadata: {
                response_metadata: { model_name },
                usage_metadata: { input_tokens: 1000, output_tokens: 10 },
              },
            })),
          )}
          session={null}
          audioRef={createRef<HTMLAudioElement>()}
          recording={null}
        />,
      ),
    );
    for (const shown of ["gpt-51,000101,010", "gpt-5-mini1,000101,010", "All models2,000202,020"])
      expect(text()).toContain(shown);

    await render({ status: "failed", reason: "no_conversation" });
    expect(text()).toContain("there was not enough conversation");
    await render({ status: "failed", reason: "analysis_failed" });
    expect(text()).toContain("the analysis failed");
  });
});
