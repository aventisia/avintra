// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import { type ChatSlideSource } from "../ChatFilePreview";
import { ChatSlideViewer } from "../ChatSlideViewer";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

vi.mock("@avplatform/ui", () => ({ Skeleton: () => null }));

const preparing: ChatSlideSource = {
  artifactId: "a",
  loadCount: () => new Promise(() => {}),
  loadSlide: () => new Promise(() => {}),
};

const open = async () => {
  const container = document.body.appendChild(document.createElement("div"));
  await act(async () => createRoot(container).render(<ChatSlideViewer source={preparing} />));
  return container.querySelector('[aria-label="Slides"]');
};

describe("ChatSlideViewer", () => {
  afterEach(() => document.body.replaceChildren());

  it("takes the focus while it prepares, so Escape and the arrow keys work at once", async () => {
    const slides = await open();
    expect(slides).not.toBeNull();
    expect(document.activeElement).toBe(slides);
  });

  it("leaves the focus in a field the user is typing in", async () => {
    const field = document.body.appendChild(document.createElement("textarea"));
    field.focus();
    await open();
    expect(document.activeElement).toBe(field);
  });
});
