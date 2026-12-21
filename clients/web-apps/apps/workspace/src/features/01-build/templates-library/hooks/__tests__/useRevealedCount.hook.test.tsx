// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it } from "vitest";

import { useRevealedCount } from "../useRevealedCount.hook";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

type Revealed = ReturnType<typeof useRevealedCount>;

const mounted: Array<() => void> = [];

const renderRevealedCount = async (initialKey: string) => {
  let latest: Revealed | undefined;
  const Probe = ({ resetKey }: { resetKey: string }) => {
    latest = useRevealedCount(12, resetKey);
    return null;
  };
  const root = createRoot(document.body.appendChild(document.createElement("div")));
  mounted.push(() => act(() => root.unmount()));
  const rerender = (resetKey: string) =>
    act(async () => {
      root.render(<Probe resetKey={resetKey} />);
    });
  await rerender(initialKey);

  return {
    rerender,
    current: () => latest as Revealed,
  };
};

afterEach(() => {
  mounted.splice(0).forEach((unmount) => unmount());
});

describe("useRevealedCount", () => {
  it("starts with one batch and grows by one batch per reveal", async () => {
    const view = await renderRevealedCount("a");
    expect(view.current().count).toBe(12);

    await act(async () => view.current().revealMore());
    await act(async () => view.current().revealMore());

    expect(view.current().count).toBe(36);
  });

  it("returns to one batch when the key changes and stays there when the old key comes back", async () => {
    const view = await renderRevealedCount("a");
    await act(async () => view.current().revealMore());
    await act(async () => view.current().revealMore());

    await view.rerender("b");
    expect(view.current().count).toBe(12);

    await view.rerender("a");
    expect(view.current().count).toBe(12);
  });
});
