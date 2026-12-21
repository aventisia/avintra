import { type ColumnDef } from "@tanstack/react-table";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { TableCN } from "../TableCN";
import { useTableCN } from "../hooks/useTableCN.hook";

type Item = { id: string; name: string };

const ITEMS: Item[] = Array.from({ length: 30 }, (_, index) => ({
  id: `i${index + 1}`,
  name: `Item ${index + 1}`,
}));

const COLUMNS: ColumnDef<Item>[] = [{ accessorKey: "name" }];

const Probe = ({ visibleRowCount }: { visibleRowCount?: number }) => {
  const { table } = useTableCN<Item>({
    data: ITEMS,
    columns: COLUMNS,
    getRowId: (item) => item.id,
    paginate: false,
  });

  return <TableCN table={table} showPagination={false} visibleRowCount={visibleRowCount} />;
};

const countBodyRows = (visibleRowCount?: number) => {
  const markup = renderToStaticMarkup(
    <MemoryRouter>
      <Probe visibleRowCount={visibleRowCount} />
    </MemoryRouter>,
  );
  return (markup.split("<tbody")[1] ?? "").split("<tr").length - 1;
};

describe("TableCN visibleRowCount", () => {
  it("renders only the first rows of the row model", () => {
    expect(countBodyRows(12)).toBe(12);
  });

  it("renders every row when no count is given", () => {
    expect(countBodyRows()).toBe(30);
  });
});
