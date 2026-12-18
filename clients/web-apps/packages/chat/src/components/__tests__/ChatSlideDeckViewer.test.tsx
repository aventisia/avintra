// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ChatSlideDeckViewer } from "../ChatSlideDeckViewer";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

vi.mock("../ChatHtmlPreviewFrame", () => ({
  ChatHtmlPreviewFrame: ({ html }: { html: string }) => <div data-testid="frame">{html}</div>,
}));
vi.mock("@avplatform/ui/lib", () => ({
  cn: (...names: (string | false | undefined)[]) => names.filter(Boolean).join(" "),
}));
vi.mock("@avplatform/ui/tooltip", () => ({
  Tooltip: ({ children }: { children: React.ReactNode }) => children,
}));

const DECK = `<section class="slide">First</section><section class="slide">Second</section><section class="slide">Third</section>`;

const open = async (html = DECK) => {
  const container = document.body.appendChild(document.createElement("div"));
  await act(async () =>
    createRoot(container).render(<ChatSlideDeckViewer html={html} title="Deck" />),
  );
  return container;
};
const status = (root: HTMLElement) => root.querySelector('[role="status"]')?.textContent;
const frameText = (root: HTMLElement) => root.querySelector('[data-testid="frame"]')?.textContent;
const button = (root: HTMLElement, label: string) =>
  root.querySelector<HTMLButtonElement>(`button[aria-label="${label}"]`)!;
const press = async (root: HTMLElement, key: string) =>
  act(async () => {
    root
      .querySelector('[aria-label="Slides"]')!
      .dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
  });

describe("ChatSlideDeckViewer", () => {
  const scrollIntoView = vi.fn();
  beforeEach(() => {
    scrollIntoView.mockClear();
    Element.prototype.scrollIntoView = scrollIntoView;
  });
  afterEach(() => document.body.replaceChildren());

  it("shows one slide at a time with its position", async () => {
    const root = await open();
    expect(status(root)).toBe("1 of 3");
    expect(frameText(root)).toContain("First");
    expect(frameText(root)).not.toContain("Second");
  });

  it("moves with Previous, Next and the arrow keys, stopping at the ends", async () => {
    const root = await open();
    expect(button(root, "Previous slide").disabled).toBe(true);
    await act(async () => button(root, "Next slide").click());
    expect(status(root)).toBe("2 of 3");
    expect(frameText(root)).toContain("Second");
    await press(root, "ArrowRight");
    await press(root, "ArrowRight");
    expect(status(root)).toBe("3 of 3");
    expect(button(root, "Next slide").disabled).toBe(true);
    await press(root, "ArrowLeft");
    expect(status(root)).toBe("2 of 3");
    await press(root, "Home");
    expect(status(root)).toBe("1 of 3");
  });

  it("shows a picture of each slide in the strip", async () => {
    const root = await open();
    const thumbnails = root.querySelectorAll('[aria-label="Slide strip"] [data-testid="frame"]');
    expect(thumbnails).toHaveLength(3);
    expect(thumbnails[1]?.textContent).toContain("Second");
  });

  it("jumps from the slide strip", async () => {
    const root = await open();
    await act(async () => button(root, "Go to slide 3").click());
    expect(status(root)).toBe("3 of 3");
    expect(button(root, "Go to slide 3").getAttribute("aria-current")).toBe("true");
  });

  it("keeps the current slide in view in the strip", async () => {
    const root = await open();
    await press(root, "End");
    expect(scrollIntoView.mock.contexts.at(-1)).toBe(button(root, "Go to slide 3"));
  });

  it("keeps clicks out of the slide, so the arrow keys keep working", async () => {
    const root = await open();
    expect(
      root.querySelector('[data-testid="frame"]')!.closest(".pointer-events-none"),
    ).not.toBeNull();
  });

  it("shows the slide's text with a note when the page's policy blocks the frame", async () => {
    const root = await open();
    await act(async () => {
      document.dispatchEvent(
        Object.assign(new Event("securitypolicyviolation"), { effectiveDirective: "frame-src" }),
      );
    });
    expect(root.querySelector('[data-testid="frame"]')).toBeNull();
    expect(root.textContent).toContain("can't be shown here");
    await press(root, "ArrowRight");
    expect([...root.querySelectorAll("p")].map((p) => p.textContent)).toContain("Second");
  });

  it("zooms in and out and resets", async () => {
    const root = await open();
    await act(async () => button(root, "Zoom in").click());
    expect(button(root, "Reset zoom").textContent).toBe("125%");
    await act(async () => button(root, "Zoom out").click());
    await act(async () => button(root, "Zoom out").click());
    expect(button(root, "Reset zoom").textContent).toBe("75%");
    await act(async () => button(root, "Reset zoom").click());
    expect(button(root, "Reset zoom").textContent).toBe("100%");
  });

  it("takes the focus so the arrow keys work at once", async () => {
    const root = await open();
    expect(document.activeElement).toBe(root.querySelector('[aria-label="Slides"]'));
  });

  it("shows a page with no slides as a plain page", async () => {
    const root = await open("<p>No slides here</p>");
    expect(frameText(root)).toBe("<p>No slides here</p>");
    expect(root.querySelector('[aria-label="Slides"]')).toBeNull();
  });
});
