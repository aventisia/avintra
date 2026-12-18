// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ChatPdfPagesContext } from "../../constants/chat-pdf.constant";
import { ChatFilePreview, type ChatPreviewFile } from "../ChatFilePreview";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

vi.mock("@avplatform/ui", () => ({ Skeleton: () => null }));
vi.mock("@avplatform/ui/buttons", () => ({ Button: () => null }));
vi.mock("@avplatform/ui/sonner", () => ({ toast: {} }));
vi.mock("@avplatform/ui/tooltip", () => ({
  Tooltip: ({ children }: { children: unknown }) => children,
}));
vi.mock("@avplatform/ui/utils", () => ({ downloadBlob: () => {} }));
vi.mock("@avplatform/ui/lib", () => ({
  FIELD_SURFACE: "",
  cn: (...parts: unknown[]) => parts.filter(Boolean).join(" "),
}));
vi.mock("@avplatform/ui/hooks", () => ({ useCopyToClipboard: () => ({}) }));
vi.mock("react-markdown", () => ({ default: () => null }));
vi.mock("remark-gfm", () => ({ default: () => null }));
vi.mock("../ChatOfficePreview", () => ({ ChatOfficePreview: () => null }));
vi.mock("../ChatCodeBlock", () => ({ ChatCodeBlock: () => null }));

const pdf: ChatPreviewFile = {
  name: "report.pdf",
  contentType: "application/pdf",
  sizeBytes: 10,
  url: "blob:http://localhost/1",
};

const open = async (PdfPages?: (props: { url: string; name: string }) => JSX.Element) => {
  const container = document.body.appendChild(document.createElement("div"));
  const preview = <ChatFilePreview file={pdf} isLoading={false} onClose={() => {}} />;
  await act(async () =>
    createRoot(container).render(
      PdfPages ? (
        <ChatPdfPagesContext.Provider value={PdfPages}>{preview}</ChatPdfPagesContext.Provider>
      ) : (
        preview
      ),
    ),
  );
  return container;
};

describe("ChatFilePreview PDF", () => {
  afterEach(() => document.body.replaceChildren());

  it("shows the app's page view instead of the browser frame when one is supplied", async () => {
    const container = await open(({ url, name }) => (
      <div data-testid="pages">{`${name} ${url}`}</div>
    ));
    expect(container.querySelector("iframe")).toBeNull();
    expect(container.querySelector('[data-testid="pages"]')?.textContent).toBe(
      "report.pdf blob:http://localhost/1",
    );
  });

  it("falls back to the browser frame when no page view is supplied", async () => {
    const container = await open();
    expect(container.querySelector("iframe")).not.toBeNull();
  });
});
