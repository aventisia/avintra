import { describe, expect, it } from "vitest";
import * as XLSX from "xlsx";

import { dataUrlToBytes, officeKindOf, readOfficePreview } from "../office-preview.util";
import { MAX_SHEET_COLUMNS, MAX_SHEET_ROWS, readWorkbookPreview } from "../sheet-preview.util";

const PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation";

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
  it("names the Word and Excel types and nothing else", () => {
    expect(officeKindOf(PPTX)).toBeNull();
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

describe("readOfficePreview", () => {
  it("rejects an empty or damaged file", async () => {
    await expect(readOfficePreview(new Uint8Array(), "excel")).rejects.toThrow();
    await expect(
      readOfficePreview(new TextEncoder().encode("not a zip"), "word"),
    ).rejects.toThrow();
  });
});

describe("hostile input", () => {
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
    const bytes = zip({ "xl/workbook.xml": "<workbook/>" });
    const view = new DataView(bytes.buffer);
    const eocd = bytes.length - 22;
    view.setUint32(view.getUint32(eocd + 16, true) + 24, 0x7fffffff, true);
    await expect(readOfficePreview(bytes, "excel")).rejects.toThrow();
  });
});
