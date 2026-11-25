"use client";

import {
  flexRender,
  getCoreRowModel,
  useReactTable,
  type ColumnDef,
} from "@tanstack/react-table";
import { ArrowDown, ArrowUp, ArrowUpDown } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

export type SortState<K extends string> = { key: K; desc: boolean };

type ColumnMeta = { align?: "right"; className?: string; sortKey?: string };

/**
 * Server-paginated table. Desktop gets a real <table>; phones get `renderCard` per row, because
 * a 5-column table at 360px is unusable. Sorting is server-side: headers with `meta.sortKey`
 * become buttons that call `onSort`.
 */
export function DataTable<T, K extends string>({
  data,
  columns,
  getRowId,
  onRowClick,
  renderCard,
  sort,
  onSort,
  caption,
  loading,
}: {
  data: T[];
  columns: ColumnDef<T, unknown>[];
  getRowId: (row: T) => string;
  onRowClick?: (row: T) => void;
  renderCard: (row: T) => ReactNode;
  sort?: SortState<K>;
  onSort?: (key: K) => void;
  caption: string;
  loading?: boolean;
}) {
  const table = useReactTable({
    data,
    columns,
    getRowId,
    getCoreRowModel: getCoreRowModel(),
    manualSorting: true,
    manualPagination: true,
  });

  return (
    <div className={cn("transition-opacity", loading && "opacity-60")} aria-busy={loading}>
      {/* Phones */}
      <ul className="flex flex-col gap-2 md:hidden" aria-label={caption}>
        {data.map((row) => (
          <li key={getRowId(row)}>
            {onRowClick ? (
              <button
                type="button"
                onClick={() => onRowClick(row)}
                className="card block w-full p-4 text-left active:bg-surface-muted"
              >
                {renderCard(row)}
              </button>
            ) : (
              <div className="card p-4">{renderCard(row)}</div>
            )}
          </li>
        ))}
      </ul>

      {/* Tablet & desktop */}
      <div className="card hidden overflow-hidden md:block">
        <table className="w-full text-sm">
          <caption className="sr-only">{caption}</caption>
          <thead>
            {table.getHeaderGroups().map((hg) => (
              <tr key={hg.id} className="border-b border-border bg-surface-muted/60">
                {hg.headers.map((header) => {
                  const meta = header.column.columnDef.meta as ColumnMeta | undefined;
                  const sortKey = meta?.sortKey as K | undefined;
                  const active = sortKey !== undefined && sort?.key === sortKey;
                  const label = flexRender(header.column.columnDef.header, header.getContext());
                  return (
                    <th
                      key={header.id}
                      scope="col"
                      aria-sort={active ? (sort.desc ? "descending" : "ascending") : undefined}
                      className={cn(
                        "h-11 px-4 text-left text-xs font-semibold tracking-wide text-muted uppercase",
                        meta?.align === "right" && "text-right",
                        meta?.className,
                      )}
                    >
                      {sortKey && onSort ? (
                        <button
                          type="button"
                          onClick={() => onSort(sortKey)}
                          className={cn(
                            "inline-flex items-center gap-1 rounded-md uppercase hover:text-foreground",
                            active && "text-foreground",
                          )}
                        >
                          {label}
                          {active ? (
                            sort.desc ? <ArrowDown className="size-3.5" aria-hidden /> : <ArrowUp className="size-3.5" aria-hidden />
                          ) : (
                            <ArrowUpDown className="size-3.5 opacity-50" aria-hidden />
                          )}
                        </button>
                      ) : (
                        label
                      )}
                    </th>
                  );
                })}
              </tr>
            ))}
          </thead>
          <tbody>
            {table.getRowModel().rows.map((row) => (
              <tr
                key={row.id}
                onClick={onRowClick ? () => onRowClick(row.original) : undefined}
                className={cn(
                  "border-b border-border last:border-0",
                  onRowClick && "cursor-pointer hover:bg-surface-muted/70",
                )}
              >
                {row.getVisibleCells().map((cell, i) => {
                  const meta = cell.column.columnDef.meta as ColumnMeta | undefined;
                  return (
                    <td
                      key={cell.id}
                      className={cn("px-4 py-3 align-middle", meta?.align === "right" && "text-right", meta?.className)}
                    >
                      {/* The first cell carries a real button so keyboard users can open rows. */}
                      {i === 0 && onRowClick ? (
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onRowClick(row.original);
                          }}
                          className="w-full rounded-md text-left"
                        >
                          {flexRender(cell.column.columnDef.cell, cell.getContext())}
                        </button>
                      ) : (
                        flexRender(cell.column.columnDef.cell, cell.getContext())
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export function Pagination({
  total,
  limit,
  offset,
  onChange,
  noun,
}: {
  total: number;
  limit: number;
  offset: number;
  onChange: (offset: number) => void;
  noun: string;
}) {
  // "1 product", "2 products"
  const label = total === 1 ? noun.replace(/s$/, "") : noun;
  if (total <= limit) {
    return <p className="mt-3 text-sm text-foreground-secondary">{`${total} ${label}`}</p>;
  }
  const from = offset + 1;
  const to = Math.min(offset + limit, total);
  return (
    <nav aria-label="Pagination" className="mt-3 flex items-center justify-between gap-3 text-sm text-foreground-secondary">
      <p>
        {from}–{to} of {total} {label}
      </p>
      <div className="flex gap-2">
        <button
          type="button"
          disabled={offset === 0}
          onClick={() => onChange(Math.max(0, offset - limit))}
          className="h-10 rounded-xl border border-border bg-surface px-4 font-medium text-foreground disabled:opacity-40"
        >
          Previous
        </button>
        <button
          type="button"
          disabled={to >= total}
          onClick={() => onChange(offset + limit)}
          className="h-10 rounded-xl border border-border bg-surface px-4 font-medium text-foreground disabled:opacity-40"
        >
          Next
        </button>
      </div>
    </nav>
  );
}
