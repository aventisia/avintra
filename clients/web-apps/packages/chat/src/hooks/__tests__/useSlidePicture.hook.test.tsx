// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { type ChatSlideSource } from "../../components/ChatFilePreview";
import { useSlidePicture } from "../useSlidePicture.hook";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const revoke = vi.fn();

beforeEach(() => {
  revoke.mockClear();
  URL.createObjectURL = () => "blob:slide";
  URL.revokeObjectURL = revoke;
});

const render = async (loadSlide: ChatSlideSource["loadSlide"], isNear: boolean) => {
  const source: ChatSlideSource = { artifactId: "a", loadCount: async () => 1, loadSlide };
  let picture: string | null = null;
  const Probe = () => {
    picture = useSlidePicture(source, 2, isNear);
    return null;
  };
  const root = createRoot(document.createElement("div"));
  await act(async () => root.render(<Probe />));
  return { picture: () => picture, unmount: () => act(async () => root.unmount()) };
};

describe("useSlidePicture", () => {
  it("loads nothing until the slide is near", async () => {
    const loadSlide = vi.fn(async () => new Blob());
    const probe = await render(loadSlide, false);
    expect(loadSlide).not.toHaveBeenCalled();
    expect(probe.picture()).toBeNull();
  });

  it("gives the picture and releases it on unmount", async () => {
    const loadSlide = vi.fn(async () => new Blob());
    const probe = await render(loadSlide, true);
    expect(loadSlide).toHaveBeenCalledWith("a", 2);
    expect(probe.picture()).toBe("blob:slide");
    await probe.unmount();
    expect(revoke).toHaveBeenCalledWith("blob:slide");
  });

  it("is failed when loading fails", async () => {
    const probe = await render(() => Promise.reject(new Error("no")), true);
    expect(probe.picture()).toBe("failed");
  });
});
