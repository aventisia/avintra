import { describe, expect, it } from "vitest";
import * as XLSX from "xlsx";

import { dataUrlToBytes, officeKindOf, readOfficePreview } from "../office-preview.util";
import { MAX_SHEET_COLUMNS, MAX_SHEET_ROWS, readWorkbookPreview } from "../sheet-preview.util";
import { readSlidesPreview, slideXmlToPreview } from "../slide-preview.util";

const PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation";

const slideXml = (title: string, bullets: string[]) =>
  `<p:sld><p:cSld><p:spTree>` +
  `<p:sp><p:nvSpPr><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr><p:txBody><a:p><a:r><a:t>${title}</a:t></a:r></a:p></p:txBody></p:sp>` +
  `<p:sp><p:nvSpPr><p:nvPr><p:ph idx="1"/></p:nvPr></p:nvSpPr><p:txBody>${bullets
    .map((bullet) => `<a:p><a:r><a:t>${bullet}</a:t></a:r></a:p>`)
    .join("")}</p:txBody></p:sp>` +
  `</p:spTree></p:cSld></p:sld>`;

const generatedSlideXml = (title: string, bullets: string[]) => {
  const box = (id: number, paragraphs: string) =>
    `<p:sp><p:nvSpPr><p:cNvPr id="${id}" name="TextBox ${id}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:txBody><a:bodyPr/><a:lstStyle/>${paragraphs}</p:txBody></p:sp>`;
  const heading = title
    ? box(2, `<a:p><a:pPr algn="ctr"><a:defRPr b="1"/></a:pPr><a:r><a:t>${title}</a:t></a:r></a:p>`)
    : "";
  const list = bullets.length
    ? box(
        3,
        bullets
          .map(
            (bullet) =>
              `<a:p><a:pPr marL="342900" indent="-228600"><a:buChar char="•"/></a:pPr><a:r><a:t>${bullet}</a:t></a:r></a:p>`,
          )
          .join(""),
      )
    : "";
  return `<p:sld><p:cSld><p:spTree>${heading}${list}</p:spTree></p:cSld></p:sld>`;
};

const zip = (entries: Record<string, string>) => {
  const archive = XLSX.CFB.utils.cfb_new();
  for (const [path, content] of Object.entries(entries))
    XLSX.CFB.utils.cfb_add(archive, path, new TextEncoder().encode(content));
  return new Uint8Array(XLSX.CFB.write(archive, { type: "array", fileType: "zip" }) as ArrayBuffer);
};

const workbook = (sheets: Record<string, unknown[][]>) => {
  const book = XLSX.utils.book_new();
  for (const [name, rows] of Object.entries(sheets))
    XLSX.utils.book_append_sheet(book, XLSX.utils.aoa_to_sheet(rows), name);
  return new Uint8Array(XLSX.write(book, { type: "array", bookType: "xlsx" }) as ArrayBuffer);
};

describe("officeKindOf", () => {
  it("names the three Office types and nothing else", () => {
    expect(officeKindOf(PPTX)).toBe("powerpoint");
    expect(
      officeKindOf("application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    ).toBe("word");
    expect(officeKindOf("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")).toBe(
      "excel",
    );
    expect(officeKindOf("application/pdf")).toBeNull();
    expect(officeKindOf("text/csv")).toBeNull();
  });
});

describe("dataUrlToBytes", () => {
  it("decodes base64 bytes and rejects other URLs", () => {
    expect([...dataUrlToBytes("data:application/octet-stream;base64,AAH/")!]).toEqual([0, 1, 255]);
    expect(dataUrlToBytes("https://example.com/a.docx")).toBeNull();
  });
});

describe("readWorkbookPreview", () => {
  it("reads each sheet and shows formulas as their calculated value", async () => {
    const book = XLSX.utils.book_new();
    const sheet = XLSX.utils.aoa_to_sheet([
      ["Item", "Total"],
      ["A", 1],
    ]);
    sheet["B2"] = { t: "n", v: 2, f: "1+1" };
    XLSX.utils.book_append_sheet(book, sheet, "Sales");
    XLSX.utils.book_append_sheet(book, XLSX.utils.aoa_to_sheet([["x"]]), "Other");
    const bytes = new Uint8Array(
      XLSX.write(book, { type: "array", bookType: "xlsx" }) as ArrayBuffer,
    );

    const sheets = await readWorkbookPreview(bytes);

    expect(sheets.map((s) => s.name)).toEqual(["Sales", "Other"]);
    expect(sheets[0]!.rows).toEqual([
      ["Item", "Total"],
      ["A", "2"],
    ]);
  });

  it("keeps the first rows of a long sheet and reports the total", async () => {
    const rows = Array.from({ length: 1500 }, (_, i) => [`row ${i}`]);
    const [sheet] = await readWorkbookPreview(workbook({ Big: rows }));
    expect(sheet!.rows).toHaveLength(MAX_SHEET_ROWS);
    expect(sheet!.totalRows).toBe(1500);
    expect(sheet!.rows[MAX_SHEET_ROWS - 1]).toEqual([`row ${MAX_SHEET_ROWS - 1}`]);
  });

  it("returns an empty sheet as no rows", async () => {
    const book = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(book, {}, "Empty");
    const bytes = new Uint8Array(
      XLSX.write(book, { type: "array", bookType: "xlsx" }) as ArrayBuffer,
    );
    expect(await readWorkbookPreview(bytes)).toEqual([{ name: "Empty", rows: [], totalRows: 0 }]);
  });
});

describe("slides", () => {
  it("splits a slide into its title and text lines and decodes entities", () => {
    expect(slideXmlToPreview(slideXml("Q1 &amp; Q2", ["One", "Two"]))).toEqual({
      title: "Q1 & Q2",
      lines: ["One", "Two"],
    });
  });

  it("takes the unbulleted first paragraph as the title of a slide the assistant built", () => {
    expect(slideXmlToPreview(generatedSlideXml("Plan", ["One", "Two"]))).toEqual({
      title: "Plan",
      lines: ["One", "Two"],
    });
    expect(slideXmlToPreview(generatedSlideXml("Only a title", []))).toEqual({
      title: "Only a title",
      lines: [],
    });
  });

  it("keeps bullets as bullets on a generated slide with no title", () => {
    expect(slideXmlToPreview(generatedSlideXml("", ["One", "Two"]))).toEqual({
      title: "",
      lines: ["One", "Two"],
    });
  });

  it("reads slides in number order, not archive order", async () => {
    const bytes = zip({
      "ppt/slides/slide10.xml": slideXml("Ten", []),
      "ppt/slides/slide2.xml": slideXml("Two", ["b"]),
      "ppt/slides/slide1.xml": slideXml("One", ["a"]),
    });
    const slides = await readSlidesPreview(bytes);
    expect(slides.map((slide) => slide.title)).toEqual(["One", "Two", "Ten"]);
  });

  it("rejects an archive with no slides", async () => {
    await expect(
      readSlidesPreview(zip({ "word/document.xml": "<w:document/>" })),
    ).rejects.toThrow();
  });
});

describe("readOfficePreview", () => {
  it("rejects an empty or damaged file", async () => {
    await expect(readOfficePreview(new Uint8Array(), "excel")).rejects.toThrow();
    await expect(
      readOfficePreview(new TextEncoder().encode("not a zip"), "powerpoint"),
    ).rejects.toThrow();
  });
});

describe("hostile input", () => {
  it("reads an unclosed-tag slide in linear time", () => {
    const started = Date.now();
    slideXmlToPreview(`<p:sp `.repeat(60000));
    slideXmlToPreview(`<p:sp><a:p>${"<a:t ".repeat(60000)}`);
    slideXmlToPreview(`<p:sp>${"<a:p ".repeat(60000)}</p:sp>`);
    expect(Date.now() - started).toBeLessThan(1000);
  });

  it("keeps a very wide sheet to the column cap", async () => {
    const book = XLSX.utils.book_new();
    const sheet = XLSX.utils.aoa_to_sheet([["a"]]);
    sheet["!ref"] = "A1:XFD3";
    XLSX.utils.book_append_sheet(book, sheet, "Wide");
    const bytes = new Uint8Array(
      XLSX.write(book, { type: "array", bookType: "xlsx" }) as ArrayBuffer,
    );
    const [wide] = await readWorkbookPreview(bytes);
    expect(wide!.rows[0]).toHaveLength(MAX_SHEET_COLUMNS);
  });

  it("refuses an archive that declares an oversized unpacked size", async () => {
    const bytes = zip({ "ppt/slides/slide1.xml": slideXml("A", []) });
    const view = new DataView(bytes.buffer);
    const eocd = bytes.length - 22;
    view.setUint32(view.getUint32(eocd + 16, true) + 24, 0x7fffffff, true);
    await expect(readOfficePreview(bytes, "powerpoint")).rejects.toThrow();
  });
});
