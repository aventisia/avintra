import { describe, expect, it } from "vitest";

import { buildAttachmentPreview } from "../attachment-preview.util";
import { readDataUrl } from "../chat-file.util";

const DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
const wrapped = (name: string, text: string) =>
  `<attachment name="${name}">\n${text}\n</attachment>`;

describe("buildAttachmentPreview", () => {
  it("types a Markdown file from its extension when the browser reports no type", async () => {
    const file = new File(["# Title"], "notes.md", { type: "" });

    const { file: shown, notice } = await buildAttachmentPreview({
      name: "notes.md",
      type: "document",
      contentType: "",
      file,
    });

    expect(shown.contentType).toBe("text/markdown");
    expect(readDataUrl(shown.url!)).toBe("# Title");
    expect(shown.sizeBytes).toBe(7);
    expect(notice).toBeUndefined();
  });

  it("shows a restored text attachment without its wrapper, typed by its extension", async () => {
    const { file } = await buildAttachmentPreview({
      name: "data.csv",
      type: "document",
      contentType: "text/plain",
      content: [{ type: "text", text: wrapped("data.csv", "a,b\n1,2") } as never],
    });

    expect(file.contentType).toBe("text/csv");
    expect(readDataUrl(file.url!)).toBe("a,b\n1,2");
  });

  it("opens a Word file in the composer as the original, which the viewer cannot render", async () => {
    const file = new File(["bytes"], "plan.docx", { type: DOCX });

    const {
      file: shown,
      notice,
      release,
    } = await buildAttachmentPreview({
      name: "plan.docx",
      type: "document",
      contentType: DOCX,
      file,
    });

    expect(shown.contentType).toBe(DOCX);
    expect(shown.url).toMatch(/^blob:/);
    expect(readDataUrl(shown.url!)).toBeNull();
    expect(notice).toBeUndefined();
    release();
  });

  it("shows a sent Word file as the text the assistant read, downloadable as .txt", async () => {
    const extracted = new File(["Quarterly plan"], "plan.docx", { type: "text/plain" });

    const { file, notice } = await buildAttachmentPreview({
      name: "plan.docx",
      type: "document",
      contentType: DOCX,
      file: extracted,
      content: [{ type: "text", text: wrapped("plan.docx", "Quarterly plan") } as never],
    });

    expect(file.name).toBe("plan.docx.txt");
    expect(file.contentType).toBe("text/plain");
    expect(readDataUrl(file.url!)).toBe("Quarterly plan");
    expect(notice).toBe("Text the assistant read from this file");
  });

  it("shows a restored Excel file as extracted text with the note", async () => {
    const { file, notice } = await buildAttachmentPreview({
      name: "sales.xlsx",
      type: "document",
      contentType: "text/plain",
      content: [{ type: "text", text: wrapped("sales.xlsx", "Sheet1\nq1,10") } as never],
    });

    expect(file.name).toBe("sales.xlsx.txt");
    expect(readDataUrl(file.url!)).toBe("Sheet1\nq1,10");
    expect(notice).toBe("Text the assistant read from this file");
  });

  it("serves a PDF from its own blob URL, from the file or from the sent content", async () => {
    const pdf = new File(["%PDF-1.4"], "a.pdf", { type: "application/pdf" });
    const fromFile = await buildAttachmentPreview({
      name: "a.pdf",
      type: "document",
      contentType: "application/pdf",
      file: pdf,
    });
    const fromContent = await buildAttachmentPreview({
      name: "a.pdf",
      type: "document",
      contentType: "application/pdf",
      content: [
        {
          type: "file",
          data: `data:application/pdf;base64,${btoa("%PDF-1.4")}`,
          mimeType: "application/pdf",
        } as never,
      ],
    });

    for (const { file } of [fromFile, fromContent]) {
      expect(file.contentType).toBe("application/pdf");
      expect(file.url).toMatch(/^blob:/);
      expect(file.sizeBytes).toBe(8);
    }
  });

  it("falls back to the file's own type for an extension that is also an object property", async () => {
    const file = new File(["text"], "notes.constructor", { type: "text/plain" });

    const { file: shown } = await buildAttachmentPreview({
      name: "notes.constructor",
      type: "document",
      contentType: "text/plain",
      file,
    });

    expect(shown.contentType).toBe("text/plain");
  });

  it("types a PDF as application/pdf when the browser reports no type", async () => {
    const pdf = new File(["%PDF-1.4"], "a.pdf", { type: "" });

    const { file } = await buildAttachmentPreview({
      name: "a.pdf",
      type: "document",
      contentType: "",
      file: pdf,
    });
    const blob = await (await fetch(file.url!)).blob();

    expect(blob.type).toBe("application/pdf");
  });

  it("offers a file that is not a PDF as a download instead of a PDF frame", async () => {
    const notPdf = new File(["not a pdf"], "broken.pdf", { type: "application/pdf" });

    const { file } = await buildAttachmentPreview({
      name: "broken.pdf",
      type: "document",
      contentType: "application/pdf",
      file: notPdf,
    });

    expect(file.contentType).toBe("application/octet-stream");
    expect(file.name).toBe("broken.pdf");
    expect(file.url).toMatch(/^blob:/);
  });

  it("shows an image from its sent data URL when the file is gone", async () => {
    const { file } = await buildAttachmentPreview({
      name: "shot.png",
      type: "image",
      contentType: "image/png",
      content: [{ type: "image", image: `data:image/png;base64,${btoa("png")}` } as never],
    });

    expect(file.contentType).toBe("image/png");
    expect(file.url).toMatch(/^blob:/);
    expect(file.sizeBytes).toBe(3);
  });

  it("offers nothing to render for an attachment with no data", async () => {
    const { file } = await buildAttachmentPreview({
      name: "gone.png",
      type: "image",
      contentType: "image/png",
    });

    expect(file.url).toBeNull();
  });
});
