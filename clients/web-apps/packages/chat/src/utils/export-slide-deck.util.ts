import { SLIDE_HEIGHT, SLIDE_SELECTOR, SLIDE_WIDTH } from "./slide-deck.util";

const PIXELS_PER_INCH = 96;
const EMPTY_IMAGE =
  "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7";
const FRAME_POLICY = [
  "default-src 'none'",
  "img-src data:",
  "style-src 'unsafe-inline' https://fonts.googleapis.com",
  "font-src data: https://fonts.gstatic.com",
].join("; ");
const IMAGE_PROPERTIES = [
  "background-image",
  "list-style-image",
  "border-image-source",
  "mask-image",
  "content",
];
const PSEUDO_ELEMENTS = ["before", "after"];
const strippedAttribute = (pseudo: string) => `data-export-strip-${pseudo}`;

// IMPORTANT NOTE: an !important rule in the first cascade layer beats every other !important rule in the page's style sheets, so the deck can't put a stripped image back.
const STRIP_PSEUDO_IMAGES = `<style>@layer export-strip{${PSEUDO_ELEMENTS.flatMap((pseudo) =>
  IMAGE_PROPERTIES.map(
    (property) =>
      `[${strippedAttribute(pseudo)}~="${property}"]::${pseudo}{transition:none!important;${property}:none!important}`,
  ),
).join("")}}</style>`;

const isRemoteImage = (value: string) =>
  /url\(/i.test(value.replace(/url\("data:(?:[^"\\]|\\.)*"\)/gi, ""));

const toExportPage = (html: string) => {
  const doc = new DOMParser().parseFromString(html, "text/html");
  doc.querySelectorAll("iframe,frame,object,embed,picture > source").forEach((el) => el.remove());
  doc.querySelectorAll("img").forEach((image) => {
    image.removeAttribute("srcset");
    if (!/^\s*data:/i.test(image.getAttribute("src") ?? "")) image.setAttribute("src", EMPTY_IMAGE);
  });
  doc.head.insertAdjacentHTML(
    "afterbegin",
    `<meta http-equiv="Content-Security-Policy" content="${FRAME_POLICY}">${STRIP_PSEUDO_IMAGES}`,
  );
  return `<!doctype html>${doc.documentElement.outerHTML}`;
};

const settleAnimations = (doc: Document) =>
  doc.getAnimations().forEach((animation) => {
    if (animation.effect?.getComputedTiming().endTime === Infinity) animation.cancel();
    else animation.finish();
  });

const remoteImageProperties = (style: CSSStyleDeclaration) =>
  IMAGE_PROPERTIES.filter((property) => isRemoteImage(style.getPropertyValue(property)));

const stripRemoteCssImages = (doc: Document) =>
  doc.querySelectorAll<HTMLElement | SVGElement>("*").forEach((element) => {
    remoteImageProperties(getComputedStyle(element)).forEach((property) => {
      element.style.setProperty("transition", "none", "important");
      element.style.setProperty(property, "none", "important");
    });
    PSEUDO_ELEMENTS.forEach((pseudo) => {
      const properties = remoteImageProperties(getComputedStyle(element, `::${pseudo}`));
      if (properties.length > 0)
        element.setAttribute(strippedAttribute(pseudo), properties.join(" "));
    });
  });

/**
 * Builds a PowerPoint file in the browser from a designed deck's page.
 * IMPORTANT NOTE: the page is untrusted, so it is laid out in a hidden frame whose sandbox allows no scripts;
 * allow-same-origin only lets this code read the finished layout, so the page's code never runs.
 * The export library reloads every image from the app's own page, outside the frame's policy and with the member's cookies,
 * so every image that is not a data: URL is removed before the library sees the slides.
 */
export const slideDeckToPptx = async (html: string): Promise<Blob> => {
  const frame = document.createElement("iframe");
  frame.setAttribute("sandbox", "allow-same-origin");
  frame.setAttribute("aria-hidden", "true");
  frame.tabIndex = -1;
  frame.style.cssText = `position:fixed;left:-10000px;top:0;width:${SLIDE_WIDTH}px;height:${SLIDE_HEIGHT}px;border:0`;
  const loaded = new Promise<void>((resolve) =>
    frame.addEventListener("load", () => resolve(), { once: true }),
  );
  frame.srcdoc = toExportPage(html);
  document.body.append(frame);
  try {
    await loaded;
    const page = frame.contentDocument;
    const slides = Array.from(page?.querySelectorAll<HTMLElement>(SLIDE_SELECTOR) ?? []);
    if (!page || slides.length === 0) throw new Error("The deck has no slides to export.");
    const { exportToPptx } = await import("dom-to-pptx");
    settleAnimations(page);
    stripRemoteCssImages(page);
    return await exportToPptx(slides, {
      skipDownload: true,
      autoEmbedFonts: false,
      svgAsVector: true,
      width: SLIDE_WIDTH / PIXELS_PER_INCH,
      height: SLIDE_HEIGHT / PIXELS_PER_INCH,
    });
  } finally {
    frame.remove();
  }
};

/** The `.pptx` name for a deck file: its own name with the extension swapped. */
export const pptxFileName = (name: string) => `${name.replace(/\.[^./]+$/, "")}.pptx`;
