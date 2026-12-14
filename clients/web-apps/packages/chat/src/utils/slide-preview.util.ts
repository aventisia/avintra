import { decodeXml } from "./office-text.util";

export type SlidePreview = { title: string; lines: string[] };

const XML_TAG_END = new Set([">", "/", " ", "\t", "\r", "\n"]);

const isTagAt = (xml: string, index: number, name: string) =>
  xml.startsWith(name, index) && XML_TAG_END.has(xml.charAt(index + name.length));

const elementsOf = (xml: string, tag: string) => {
  const elements: string[] = [];
  const open = `<${tag}`;
  const close = `</${tag}>`;
  let from = 0;
  for (;;) {
    const start = xml.indexOf(open, from);
    if (start < 0) return elements;
    if (!isTagAt(xml, start, open)) {
      from = start + open.length;
      continue;
    }
    const end = xml.indexOf(close, start);
    if (end < 0) return elements;
    elements.push(xml.slice(start, end + close.length));
    from = end + close.length;
  }
};

const isTitleShape = (shape: string) => {
  let from = 0;
  for (;;) {
    const start = shape.indexOf("<p:ph", from);
    if (start < 0) return false;
    const end = shape.indexOf(">", start);
    if (end < 0) return false;
    if (/\btype="(?:title|ctrTitle)"/u.test(shape.slice(start, end))) return true;
    from = end;
  }
};

const paragraphText = (paragraph: string) => {
  let text = "";
  let from = 0;
  for (;;) {
    const start = paragraph.indexOf("<a:", from);
    if (start < 0) return text.trim();
    from = start + 3;
    if (isTagAt(paragraph, start, "<a:br")) {
      text += "\n";
    } else if (isTagAt(paragraph, start, "<a:t")) {
      const tagEnd = paragraph.indexOf(">", start);
      if (tagEnd < 0) return text.trim();
      from = tagEnd;
      if (paragraph.charAt(tagEnd - 1) === "/") continue;
      const close = paragraph.indexOf("</a:t>", tagEnd);
      if (close < 0) return text.trim();
      const run = paragraph.slice(tagEnd + 1, close);
      if (!run.includes("<")) text += decodeXml(run);
      from = close;
    }
  }
};

/** Reads a `ppt/slides/slide<N>.xml` as its title and the text lines of its other shapes. A slide with no title placeholder takes its first paragraph as the title when that paragraph has no bullet, as the assistant's own decks write it. */
export const slideXmlToPreview = (xml: string): SlidePreview => {
  const shapes = elementsOf(xml, "p:sp");
  const hasTitlePlaceholder = shapes.some(isTitleShape);
  const titles: string[] = [];
  const lines: string[] = [];
  shapes.forEach((shape, shapeIndex) => {
    const isTitle = isTitleShape(shape);
    elementsOf(shape, "a:p").forEach((paragraph, paragraphIndex) => {
      const text = paragraphText(paragraph);
      if (!text) return;
      const isLeadingPlainParagraph =
        !hasTitlePlaceholder &&
        shapeIndex === 0 &&
        paragraphIndex === 0 &&
        !paragraph.includes("<a:buChar");
      (isTitle || isLeadingPlainParagraph ? titles : lines).push(text);
    });
  });
  return { title: titles.join(" "), lines };
};

/** The text of each slide, in slide-file order. */
export const readSlidesPreview = async (bytes: Uint8Array): Promise<SlidePreview[]> => {
  const XLSX = await import("xlsx");
  const archive = XLSX.CFB.read(bytes, { type: "array" });
  const paths: string[] = archive.FullPaths;
  const slides: { number: number; content: ArrayLike<number> }[] = [];
  paths.forEach((path, index) => {
    const number = /(?:^|\/)ppt\/slides\/slide(\d+)\.xml$/u.exec(path)?.[1];
    const content = archive.FileIndex[index]?.content;
    if (number && content) slides.push({ number: Number(number), content });
  });
  slides.sort((a, b) => a.number - b.number);
  if (slides.length === 0) throw new Error("The presentation has no slides.");
  return slides.map(({ content }) =>
    slideXmlToPreview(new TextDecoder().decode(Uint8Array.from(content))),
  );
};
