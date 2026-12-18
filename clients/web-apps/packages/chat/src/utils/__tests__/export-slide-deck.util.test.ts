// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";

import { pptxFileName, slideDeckToPptx } from "../export-slide-deck.util";

const exportToPptx = vi.fn(async () => new Blob(["pptx"]));
vi.mock("dom-to-pptx", () => ({
  exportToPptx: (...args: unknown[]) => exportToPptx(...(args as [])),
}));

describe("pptxFileName", () => {
  it("swaps the extension", () => {
    expect(pptxFileName("Launch.html")).toBe("Launch.pptx");
    expect(pptxFileName("Launch")).toBe("Launch.pptx");
  });
});

describe("slideDeckToPptx", () => {
  // jsdom does not load srcdoc frames, so read the page the frame was given.
  const finish = vi.fn();
  const cancel = vi.fn();
  vi.spyOn(HTMLIFrameElement.prototype, "contentDocument", "get").mockImplementation(function (
    this: HTMLIFrameElement,
  ) {
    const animation = (endTime: number) => ({
      effect: { getComputedTiming: () => ({ endTime }) },
      finish,
      cancel,
    });
    return Object.assign(new DOMParser().parseFromString(this.srcdoc, "text/html"), {
      getAnimations: () => [animation(500), animation(Infinity)],
    }) as unknown as Document;
  });
  // jsdom computes no style for pseudo-elements, so take ::before from the element's data-before.
  const computedStyle = window.getComputedStyle.bind(window);
  vi.spyOn(window, "getComputedStyle").mockImplementation((element, pseudo) => {
    if (!pseudo) return computedStyle(element);
    const style = document.createElement("i").style;
    if (pseudo === "::before")
      style.backgroundImage = (element as HTMLElement).dataset.before ?? "";
    return style;
  });
  const exportedSlide = async (html: string) => {
    let slide: HTMLElement | undefined;
    exportToPptx.mockImplementationOnce(async (...args: unknown[]) => {
      slide = (args[0] as HTMLElement[])[0];
      return new Blob(["pptx"]);
    });
    await slideDeckToPptx(html);
    return slide!;
  };

  afterEach(() => {
    exportToPptx.mockClear();
    document.body.replaceChildren();
  });

  it("exports every slide from a frame that cannot run scripts, then removes the frame", async () => {
    const seen: { sandbox: string | null; count: number } = { sandbox: null, count: 0 };
    exportToPptx.mockImplementationOnce(async (...args: unknown[]) => {
      seen.count = (args[0] as HTMLElement[]).length;
      seen.sandbox = document.querySelector("iframe")?.getAttribute("sandbox") ?? null;
      return new Blob(["pptx"]);
    });
    const blob = await slideDeckToPptx(
      `<section class="slide">a</section><section class="slide">b</section>`,
    );
    expect(blob.size).toBeGreaterThan(0);
    expect(seen).toEqual({ sandbox: "allow-same-origin", count: 2 });
    expect(document.querySelector("iframe")).toBeNull();
  });

  it("hands the library no image that is not a data: URL", async () => {
    const data = "data:image/png;base64,AAAA";
    const slide = await exportedSlide(
      `<section class="slide">
        <img id="app" src="/api/x" srcset="/api/x2 2x"><img id="own" src="${data}">
        <picture><source srcset="/api/y"><img src="${data}"></picture><iframe src="/api/z"></iframe>
        <div style="background-image:url('/api/css')" data-before="url('/api/before')"></div><p style="background-image:url('${data}')"></p>
      </section>`,
    );
    const images = [...slide.querySelectorAll("img")];
    expect(images.every((image) => image.src.startsWith("data:"))).toBe(true);
    expect(slide.querySelector<HTMLImageElement>("#own")!.src).toBe(data);
    expect(slide.querySelector("[srcset], source, iframe")).toBeNull();
    const box = slide.querySelector("div")!;
    expect(box.style.backgroundImage).toBe("none");
    expect(box.getAttribute("data-export-strip-before")).toBe("background-image");
    expect(slide.querySelector("p")!.style.backgroundImage).toContain(data);
    expect(slide.querySelector("p")!.hasAttribute("data-export-strip-before")).toBe(false);
  });

  it("blocks everything but inline styles, data: images and Google Fonts in the frame", async () => {
    const slide = await exportedSlide(`<section class="slide">a</section>`);
    const policy = slide.ownerDocument.querySelector("meta")!.content;
    expect(policy).toMatch(/^default-src 'none'; img-src data:;/);
  });

  it("exports the end of the deck's animations", async () => {
    finish.mockClear();
    cancel.mockClear();
    await exportedSlide(`<section class="slide">a</section>`);
    expect([finish.mock.calls.length, cancel.mock.calls.length]).toEqual([1, 1]);
  });

  it("rejects a page with no slides", async () => {
    await expect(slideDeckToPptx("<p>none</p>")).rejects.toThrow("no slides");
    expect(exportToPptx).not.toHaveBeenCalled();
    expect(document.querySelector("iframe")).toBeNull();
  });
});
