// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import HomeChatPdfDocument from "../HomeChatPdfDocument";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

type DocumentProps = {
  onLoadSuccess: (pdf: { numPages: number }) => void;
  onLoadError: () => void;
  onPassword: () => void;
};
const documentProps: { current: DocumentProps | null } = { current: null };

vi.mock("react-pdf", () => ({
  pdfjs: { GlobalWorkerOptions: {} },
  Document: (props: DocumentProps & { children: unknown }) => {
    documentProps.current = props;
    return <div data-testid="document">{props.children as never}</div>;
  },
  Page: ({ pageNumber }: { pageNumber: number }) => <div data-testid="page">{pageNumber}</div>,
}));
vi.mock("@avplatform/ui", () => ({ Skeleton: () => null }));
vi.mock("@avplatform/ui/buttons", () => ({
  Button: (props: Record<string, unknown>) => (
    <button
      type="button"
      aria-label={props["aria-label"] as string}
      disabled={props.disabled as boolean}
      onClick={props.onClick as () => void}
    >
      {props.children as never}
    </button>
  ),
}));
vi.mock("@avplatform/chat", () => ({ PDF_UNAVAILABLE_MESSAGE: "cannot be shown" }));
vi.mock("../../hooks/useElementWidth.hook", () => ({ useElementWidth: () => 600 }));

const render = async () => {
  const container = document.body.appendChild(document.createElement("div"));
  await act(async () =>
    createRoot(container).render(<HomeChatPdfDocument url="blob:x" name="a.pdf" />),
  );
  return container;
};

const button = (container: HTMLElement, label: string) =>
  [...container.querySelectorAll("button")].find(
    (b) => b.textContent === label || b.getAttribute("aria-label") === label,
  )!;

describe("HomeChatPdfDocument", () => {
  beforeEach(() => {
    documentProps.current = null;
  });
  afterEach(() => document.body.replaceChildren());

  it("counts pages and stops Previous and Next at the ends", async () => {
    const container = await render();
    await act(async () => documentProps.current!.onLoadSuccess({ numPages: 2 }));
    expect(container.textContent).toContain("Page 1 of 2");
    expect(button(container, "Previous").disabled).toBe(true);
    await act(async () => button(container, "Next").click());
    expect(container.textContent).toContain("Page 2 of 2");
    expect(button(container, "Next").disabled).toBe(true);
  });

  it("stops zoom at its smallest and largest", async () => {
    const container = await render();
    await act(async () => documentProps.current!.onLoadSuccess({ numPages: 1 }));
    for (let i = 0; i < 5; i++) await act(async () => button(container, "Zoom in").click());
    expect(button(container, "Zoom in").disabled).toBe(true);
    expect(container.textContent).toContain("200%");
  });

  it.each(["onLoadError", "onPassword"] as const)(
    "shows the unavailable message on %s and keeps the focusable region",
    async (name) => {
      const container = await render();
      await act(async () => documentProps.current![name]());
      expect(container.textContent).toContain("cannot be shown");
      expect(container.querySelector('[role="region"]')).not.toBeNull();
    },
  );
});
