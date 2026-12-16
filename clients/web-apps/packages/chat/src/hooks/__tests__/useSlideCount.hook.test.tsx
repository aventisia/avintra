// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { describe, expect, it } from "vitest";

import { type ChatSlideSource } from "../../components/ChatFilePreview";
import { useSlideCount } from "../useSlideCount.hook";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const sourceOf = (loadCount: ChatSlideSource["loadCount"], artifactId = "a"): ChatSlideSource => ({
  artifactId,
  loadCount,
  loadSlide: () => Promise.reject(new Error("unused")),
});

const render = async (source: ChatSlideSource) => {
  const states: string[] = [];
  const Probe = () => {
    const state = useSlideCount(source);
    states.push(state.status === "ready" ? `ready:${state.count}` : state.status);
    return null;
  };
  const root = createRoot(document.createElement("div"));
  await act(async () => root.render(<Probe />));
  await act(async () => {});
  root.unmount();
  return states;
};

describe("useSlideCount", () => {
  it("is loading, then ready with the slide count", async () => {
    const states = await render(sourceOf(async () => 3));
    expect(states[0]).toBe("loading");
    expect(states.at(-1)).toBe("ready:3");
  });

  it("is an error when loading fails or the deck has no slides", async () => {
    expect((await render(sourceOf(() => Promise.reject(new Error("no"))))).at(-1)).toBe("error");
    expect((await render(sourceOf(async () => 0))).at(-1)).toBe("error");
  });
});
