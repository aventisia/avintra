export const SLIDE_WIDTH = 1280;
export const SLIDE_HEIGHT = 720;
export const SLIDE_SELECTOR = "section.slide";

const SLIDE_MARKER = /<section\b[^>]*\bclass\s*=\s*["'][^"']*(?<![\w-])slide(?![\w-])/i;
const LABEL_MAX_LENGTH = 48;
const TEXT_BLOCKS = "h1,h2,h3,h4,h5,h6,p,li,dt,dd,td,th,div,section,text";
const PAGE_RESET = `<style>html,body{margin:0;overflow:hidden}section.slide{position:fixed!important;inset:0!important;margin:0!important}</style>`;

export type SlideDeck = {
  count: number;
  /** One line per slide for the slide strip: its heading, else its first words, else its number. */
  labels: string[];
  /** Each slide's text, one entry per line, for when the designed page can't be shown. */
  texts: string[][];
  /** The whole page with only slide `index` (from 0) kept, so each slide renders alone at 1280x720. */
  pageFor: (index: number) => string;
};

/** True when an HTML file is a designed deck: `<section class="slide">` elements at the fixed slide size. */
export const isSlideDeckHtml = (html: string) =>
  SLIDE_MARKER.test(html) &&
  html.includes(`${SLIDE_WIDTH}px`) &&
  html.includes(`${SLIDE_HEIGHT}px`);

const textLinesOf = (root: Element) => {
  const walker = root.ownerDocument.createTreeWalker(
    root,
    NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT,
  );
  const lines: string[] = [];
  let block: Element | null = null;
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    if (node.nodeName.toLowerCase() === "br") block = null;
    const parent = node.parentElement;
    if (node.nodeType !== Node.TEXT_NODE || parent?.closest("style,script")) continue;
    const parentBlock = parent?.closest(TEXT_BLOCKS) ?? root;
    if (parentBlock === block) lines[lines.length - 1] += node.textContent;
    else lines.push(node.textContent ?? "");
    block = parentBlock;
  }
  return lines.map((line) => line.replace(/\s+/g, " ").trim()).filter(Boolean);
};

const labelOf = (slide: Element, index: number) => {
  const heading = slide.querySelector("h1,h2,h3");
  const text = (heading && textLinesOf(heading).join(" ")) || textLinesOf(slide).join(" ");
  return text ? text.slice(0, LABEL_MAX_LENGTH) : `Slide ${index + 1}`;
};

/** Splits a designed deck into slides; null when the page holds none. DOMParser never runs the page's scripts. */
export const parseSlideDeck = (html: string): SlideDeck | null => {
  const doc = new DOMParser().parseFromString(html, "text/html");
  const slides = Array.from(doc.querySelectorAll(SLIDE_SELECTOR));
  if (slides.length === 0) return null;
  return {
    count: slides.length,
    labels: slides.map(labelOf),
    texts: slides.map(textLinesOf),
    pageFor: (index) => {
      const copy = doc.cloneNode(true) as Document;
      copy.querySelectorAll(SLIDE_SELECTOR).forEach((slide, i) => {
        if (i !== index) slide.remove();
      });
      copy.head.insertAdjacentHTML("beforeend", PAGE_RESET);
      return `<!doctype html>${copy.documentElement.outerHTML}`;
    },
  };
};
