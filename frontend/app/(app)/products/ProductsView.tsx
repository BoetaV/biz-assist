"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { Check, Minus, Package, Plus, Upload } from "lucide-react";
import { useMemo, useState } from "react";
import { DataTable, Pagination, type SortState } from "@/components/data/DataTable";
import { CsvImportPanel } from "@/components/import/CsvImportPanel";
import { EmptyState } from "@/components/layout/EmptyState";
import { PageHeader } from "@/components/layout/PageHeader";
import { ProductFormPanel } from "@/components/products/ProductFormPanel";
import { Button } from "@/components/ui/button";
import { SearchInput } from "@/components/ui/SearchInput";
import { api, queryKeys, type ProductListParams } from "@/lib/api";
import { formatZAR } from "@/lib/format";
import { useDebounced, useUrlFlag } from "@/lib/hooks";
import type { Product } from "@/lib/schemas";
import { cn } from "@/lib/utils";

type SortKey = "name" | "unit_price";
type Status = NonNullable<ProductListParams["status"]>;
const PAGE_SIZE = 50;
const TABS: { value: Status; label: string }[] = [
  { value: "active", label: "Active" },
  { value: "archived", label: "Archived" },
  { value: "all", label: "All" },
];

export function ProductsView() {
  const [createOpen, setCreateOpen] = useUrlFlag("new");
  const [importOpen, setImportOpen] = useState(false);
  const [editing, setEditing] = useState<Product | undefined>();
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<Status>("active");
  const [sort, setSort] = useState<SortState<SortKey>>({ key: "name", desc: false });
  const [offset, setOffset] = useState(0);
  const q = useDebounced(search.trim());

  const params: ProductListParams = {
    q: q || undefined,
    status,
    sort: `${sort.desc ? "-" : ""}${sort.key}` as ProductListParams["sort"],
    limit: PAGE_SIZE,
    offset,
  };
  const list = useQuery({
    queryKey: queryKeys.productList(params),
    queryFn: () => api.products.list(params),
    placeholderData: keepPreviousData,
  });
  // Whether the business has any products at all decides between empty state and "no matches".
  const anyProducts = useQuery({
    queryKey: queryKeys.productList({ status: "all", limit: 1 }),
    queryFn: () => api.products.list({ status: "all", limit: 1 }),
  });

  const onSort = (key: SortKey) => {
    setOffset(0);
    setSort((s) => (s.key === key ? { key, desc: !s.desc } : { key, desc: false }));
  };

  const columns = useMemo<ColumnDef<Product, unknown>[]>(
    () => [
      {
        id: "name",
        header: "Product or service",
        meta: { sortKey: "name" },
        cell: ({ row: { original: p } }) => (
          <span className="block min-w-0">
            <span className="flex items-center gap-2 font-medium text-foreground">
              <span className="truncate">{p.name}</span>
              {!p.active && <ArchivedBadge />}
            </span>
            {p.description && <span className="block max-w-md truncate text-xs text-muted">{p.description}</span>}
          </span>
        ),
      },
      {
        id: "unit",
        header: "Unit",
        cell: ({ row: { original: p } }) => <span className="text-foreground-secondary">{p.unit}</span>,
      },
      {
        id: "vat",
        header: "VAT",
        cell: ({ row: { original: p } }) =>
          p.vat_applicable ? (
            <span className="inline-flex items-center gap-1 text-foreground-secondary">
              <Check className="size-4 text-success" aria-hidden /> Yes
            </span>
          ) : (
            <span className="inline-flex items-center gap-1 text-muted">
              <Minus className="size-4" aria-hidden /> No
            </span>
          ),
      },
      {
        id: "unit_price",
        header: "Price excl. VAT",
        meta: { sortKey: "unit_price", align: "right" },
        cell: ({ row: { original: p } }) => <span className="money font-semibold">{formatZAR(p.unit_price)}</span>,
      },
    ],
    [],
  );

  const data = list.data;
  const empty = anyProducts.data?.total === 0;

  return (
    <>
      <PageHeader
        title="Products & services"
        description="Things you sell, with prices, so quotes take seconds."
        actions={
          <>
            <Button variant="outline" onClick={() => setImportOpen(true)}>
              <Upload aria-hidden /> <span className="sr-only sm:not-sr-only">Import</span>
            </Button>
            <Button onClick={() => setCreateOpen(true)}>
              <Plus aria-hidden /> Add product
            </Button>
          </>
        }
      />

      {empty ? (
        <EmptyState
          icon={Package}
          title="No products yet"
          description="Save the products and services you sell most, so you never retype a price."
          action={
            <div className="flex flex-wrap justify-center gap-2">
              <Button onClick={() => setCreateOpen(true)}>
                <Plus aria-hidden /> Add product
              </Button>
              <Button variant="outline" onClick={() => setImportOpen(true)}>
                <Upload aria-hidden /> Import price list
              </Button>
            </div>
          }
        />
      ) : (
        <>
          <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <SearchInput
              value={search}
              onChange={(v) => {
                setSearch(v);
                setOffset(0);
              }}
              placeholder="Search products and services"
              label="Search products"
              className="w-full sm:max-w-md"
            />
            <div role="tablist" aria-label="Show" className="inline-flex self-start rounded-xl border border-border bg-surface p-1">
              {TABS.map((t) => (
                <button
                  key={t.value}
                  role="tab"
                  type="button"
                  aria-selected={status === t.value}
                  onClick={() => {
                    setStatus(t.value);
                    setOffset(0);
                  }}
                  className={cn(
                    "h-8 rounded-lg px-3.5 text-sm font-medium",
                    status === t.value ? "bg-primary-soft text-primary-strong" : "text-foreground-secondary hover:text-foreground",
                  )}
                >
                  {t.label}
                </button>
              ))}
            </div>
          </div>

          {data && data.total === 0 ? (
            <p className="card px-5 py-10 text-center text-sm text-muted">
              {q ? <>No products match &ldquo;{q}&rdquo;.</> : status === "archived" ? "No archived products." : "No products here."}
            </p>
          ) : (
            <DataTable
              data={data?.items ?? []}
              columns={columns}
              getRowId={(p) => p.id}
              onRowClick={setEditing}
              sort={sort}
              onSort={onSort}
              caption="Products and services"
              loading={list.isFetching && !list.isLoading}
              renderCard={(p) => (
                <span className="flex items-start justify-between gap-3">
                  <span className="min-w-0">
                    <span className="flex items-center gap-2 font-medium text-foreground">
                      <span className="truncate">{p.name}</span>
                      {!p.active && <ArchivedBadge />}
                    </span>
                    <span className="mt-0.5 block text-[13px] text-muted">
                      per {p.unit}
                      {!p.vat_applicable && " · no VAT"}
                    </span>
                  </span>
                  <span className="money shrink-0 font-semibold">{formatZAR(p.unit_price)}</span>
                </span>
              )}
            />
          )}
          {data && data.total > 0 && (
            <Pagination total={data.total} limit={PAGE_SIZE} offset={offset} onChange={setOffset} noun="products" />
          )}
        </>
      )}

      <ProductFormPanel open={createOpen} onOpenChange={setCreateOpen} />
      <ProductFormPanel open={editing !== undefined} onOpenChange={(o) => !o && setEditing(undefined)} product={editing} />
      <CsvImportPanel kind="products" open={importOpen} onOpenChange={setImportOpen} />
    </>
  );
}

function ArchivedBadge() {
  return (
    <span className="shrink-0 rounded-full bg-surface-muted px-2 py-0.5 text-[11px] font-semibold text-foreground-secondary">
      Archived
    </span>
  );
}
