export const MAX_SHEET_ROWS = 1000;

export const MAX_SHEET_COLUMNS = 200;

export type SheetPreview = { name: string; rows: string[][]; totalRows: number };

/** Each sheet as text rows, cut to the first {@link MAX_SHEET_ROWS} rows and {@link MAX_SHEET_COLUMNS} columns; formulas show their last calculated value. */
export const readWorkbookPreview = async (bytes: Uint8Array): Promise<SheetPreview[]> => {
  const XLSX = await import("xlsx");
  const workbook = XLSX.read(bytes, { type: "array", sheetRows: MAX_SHEET_ROWS + 1 });
  if (workbook.SheetNames.length === 0) throw new Error("The workbook has no sheets.");
  return workbook.SheetNames.map((name) => {
    const sheet = workbook.Sheets[name]!;
    const ref = sheet["!fullref"] ?? sheet["!ref"];
    if (!ref || !sheet["!ref"]) return { name, rows: [], totalRows: 0 };
    const full = XLSX.utils.decode_range(ref);
    const shown = XLSX.utils.decode_range(sheet["!ref"]);
    const lastRow = Math.min(shown.e.r, shown.s.r + MAX_SHEET_ROWS - 1);
    const lastColumn = Math.min(shown.e.c, shown.s.c + MAX_SHEET_COLUMNS - 1);
    const rows = XLSX.utils.sheet_to_json<string[]>(sheet, {
      header: 1,
      raw: false,
      defval: "",
      blankrows: true,
      range: { s: shown.s, e: { c: lastColumn, r: lastRow } },
    });
    return { name, rows, totalRows: full.e.r - full.s.r + 1 };
  });
};
