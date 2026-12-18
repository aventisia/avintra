// @vitest-environment jsdom
import { act, useState } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DEFAULT_ZOOM_INDEX } from "../../constants/zoom.constant";
import { ChatZoomControls } from "../ChatZoomControls";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

vi.mock("@avplatform/ui/lib", () => ({ cn: () => "" }));
vi.mock("@avplatform/ui/tooltip", () => ({
  Tooltip: ({ children }: { children: React.ReactNode }) => children,
}));

const Zoom = () => {
  const [zoomIndex, setZoomIndex] = useState(DEFAULT_ZOOM_INDEX);
  return <ChatZoomControls zoomIndex={zoomIndex} onZoomIndexChange={setZoomIndex} />;
};

describe("ChatZoomControls", () => {
  afterEach(() => document.body.replaceChildren());

  it.each([
    ["Zoom in", "200%"],
    ["Zoom out", "50%"],
  ])("stops %s at its end and resets", async (label, end) => {
    const container = document.body.appendChild(document.createElement("div"));
    await act(async () => createRoot(container).render(<Zoom />));
    const button = (name: string) =>
      container.querySelector<HTMLButtonElement>(`button[aria-label="${name}"]`)!;
    for (let i = 0; i < 5; i++) await act(async () => button(label).click());
    expect(button(label).disabled).toBe(true);
    expect(container.textContent).toBe(end);
    await act(async () => button("Reset zoom").click());
    expect(container.textContent).toBe("100%");
  });
});
