"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { ChevronRight, MessageCircle, Plus, Upload, Users } from "lucide-react";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { CustomerFormPanel } from "@/components/customers/CustomerFormPanel";
import { DataTable, Pagination, type SortState } from "@/components/data/DataTable";
import { CsvImportPanel } from "@/components/import/CsvImportPanel";
import { EmptyState } from "@/components/layout/EmptyState";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { SearchInput } from "@/components/ui/SearchInput";
import { api, queryKeys, type CustomerListParams } from "@/lib/api";
import { formatDate, formatPhone } from "@/lib/format";
import { useDebounced, useUrlFlag } from "@/lib/hooks";
import type { Customer } from "@/lib/schemas";
import { cn } from "@/lib/utils";

type SortKey = "name" | "created_at";
const PAGE_SIZE = 50;

export function CustomersView() {
  const router = useRouter();
  const [createOpen, setCreateOpen] = useUrlFlag("new");
  const [importOpen, setImportOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [tag, setTag] = useState<string | null>(null);
  const [sort, setSort] = useState<SortState<SortKey>>({ key: "name", desc: false });
  const [offset, setOffset] = useState(0);
  const q = useDebounced(search.trim());

  const params: CustomerListParams = {
    q: q || undefined,
    tag: tag ?? undefined,
    sort: `${sort.desc ? "-" : ""}${sort.key}` as CustomerListParams["sort"],
    limit: PAGE_SIZE,
    offset,
  };
  const list = useQuery({
    queryKey: queryKeys.customerList(params),
    queryFn: () => api.customers.list(params),
    placeholderData: keepPreviousData,
  });
  const tags = useQuery({ queryKey: queryKeys.customerTags, queryFn: api.customers.tags });

  const open = (c: Customer) => router.push(`/customers/${c.id}`);
  const onSort = (key: SortKey) => {
    setOffset(0);
    setSort((s) => (s.key === key ? { key, desc: !s.desc } : { key, desc: key === "created_at" }));
  };

  const columns = useMemo<ColumnDef<Customer, unknown>[]>(
    () => [
      {
        id: "name",
        header: "Customer",
        meta: { sortKey: "name" },
        cell: ({ row: { original: c } }) => (
          <span className="block min-w-0">
            <span className="block truncate font-medium text-foreground">{c.name}</span>
            {c.contact_person && <span className="block truncate text-xs text-muted">{c.contact_person}</span>}
          </span>
        ),
      },
      {
        id: "phone",
        header: "WhatsApp / phone",
        cell: ({ row: { original: c } }) => <PhoneCell customer={c} />,
      },
      {
        id: "email",
        header: "Email",
        meta: { className: "hidden lg:table-cell" },
        cell: ({ row: { original: c } }) =>
          c.email ? <span className="text-foreground-secondary">{c.email}</span> : <span className="text-muted">—</span>,
      },
      {
        id: "tags",
        header: "Tags",
        cell: ({ row: { original: c } }) => <Tags tags={c.tags} />,
      },
      {
        id: "created_at",
        header: "Added",
        meta: { sortKey: "created_at", className: "hidden xl:table-cell whitespace-nowrap" },
        cell: ({ row: { original: c } }) => (
          <span className="text-foreground-secondary">
            {formatDate(c.created_at)}
          </span>
        ),
      },
    ],
    [],
  );

  const data = list.data;
  const filtering = Boolean(q || tag);
  const empty = data && data.total === 0 && !filtering;

  return (
    <>
      <PageHeader
        title="Customers"
        description="Contacts, balances and statements for everyone you work with."
        actions={
          <>
            <Button variant="outline" onClick={() => setImportOpen(true)}>
              <Upload aria-hidden /> <span className="sr-only sm:not-sr-only">Import</span>
            </Button>
            <Button onClick={() => setCreateOpen(true)}>
              <Plus aria-hidden /> Add customer
            </Button>
          </>
        }
      />

      {empty ? (
        <EmptyState
          icon={Users}
          title="No customers yet"
          description="Add your first customer, or bring your whole list across from a spreadsheet in one go."
          action={
            <div className="flex flex-wrap justify-center gap-2">
              <Button onClick={() => setCreateOpen(true)}>
                <Plus aria-hidden /> Add customer
              </Button>
              <Button variant="outline" onClick={() => setImportOpen(true)}>
                <Upload aria-hidden /> Import from CSV
              </Button>
            </div>
          }
        />
      ) : (
        <>
          <div className="mb-4 flex flex-col gap-3">
            <SearchInput
              value={search}
              onChange={(v) => {
                setSearch(v);
                setOffset(0);
              }}
              placeholder="Search name, contact, email or phone"
              label="Search customers"
              className="max-w-md"
            />
            {tags.data && tags.data.length > 0 && (
              <div className="-mx-4 flex gap-2 overflow-x-auto px-4 pb-1 sm:mx-0 sm:flex-wrap sm:px-0" role="group" aria-label="Filter by tag">
                <TagChip active={tag === null} onClick={() => setTag(null)}>
                  All
                </TagChip>
                {tags.data.map((t) => (
                  <TagChip
                    key={t}
                    active={tag === t}
                    onClick={() => {
                      setTag(tag === t ? null : t);
                      setOffset(0);
                    }}
                  >
                    {t}
                  </TagChip>
                ))}
              </div>
            )}
          </div>

          {data && data.total === 0 ? (
            <p className="card px-5 py-10 text-center text-sm text-muted">
              No customers match {q ? <>&ldquo;{q}&rdquo;</> : "this filter"}.
            </p>
          ) : (
            <DataTable
              data={data?.items ?? []}
              columns={columns}
              getRowId={(c) => c.id}
              onRowClick={open}
              sort={sort}
              onSort={onSort}
              caption="Customers"
              loading={list.isFetching && !list.isLoading}
              renderCard={(c) => (
                <span className="flex items-center gap-3">
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium text-foreground">{c.name}</span>
                    <span className="mt-0.5 block truncate text-[13px] text-muted">
                      {c.phone_whatsapp ? formatPhone(c.phone_whatsapp) : c.email ?? c.contact_person ?? "No contact details"}
                    </span>
                    {c.tags.length > 0 && (
                      <span className="mt-2 block">
                        <Tags tags={c.tags} />
                      </span>
                    )}
                  </span>
                  <ChevronRight className="size-5 shrink-0 text-muted" aria-hidden />
                </span>
              )}
            />
          )}
          {list.isLoading && <TableSkeleton />}
          {data && data.total > 0 && (
            <Pagination total={data.total} limit={PAGE_SIZE} offset={offset} onChange={setOffset} noun="customers" />
          )}
        </>
      )}

      <CustomerFormPanel open={createOpen} onOpenChange={setCreateOpen} onSaved={open} />
      <CsvImportPanel kind="customers" open={importOpen} onOpenChange={setImportOpen} />
    </>
  );
}

function PhoneCell({ customer: c }: { customer: Customer }) {
  if (!c.phone_whatsapp) return <span className="text-muted">—</span>;
  return (
    <span className="inline-flex items-center gap-2 whitespace-nowrap">
      <span className="money text-foreground-secondary">{formatPhone(c.phone_whatsapp)}</span>
      {c.whatsapp_opt_in && (
        <span className="inline-flex items-center gap-1 rounded-full bg-success-soft px-2 py-0.5 text-[11px] font-semibold text-success-text">
          <MessageCircle className="size-3" aria-hidden />
          Opted in
        </span>
      )}
      {c.whatsapp_opted_out_at && (
        <span className="rounded-full bg-danger-soft px-2 py-0.5 text-[11px] font-semibold text-danger-text">
          Replied STOP
        </span>
      )}
    </span>
  );
}

function Tags({ tags }: { tags: string[] }) {
  if (!tags.length) return <span className="text-muted">—</span>;
  const shown = tags.slice(0, 3);
  return (
    <span className="flex flex-wrap gap-1">
      {shown.map((t) => (
        <span key={t} className="rounded-md bg-primary-soft px-2 py-0.5 text-xs font-medium text-primary-strong">
          {t}
        </span>
      ))}
      {tags.length > shown.length && <span className="px-1 text-xs text-muted">+{tags.length - shown.length}</span>}
    </span>
  );
}

function TagChip({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={cn(
        "h-9 shrink-0 rounded-full border px-3.5 text-sm font-medium transition-colors",
        active
          ? "border-primary-strong bg-primary-strong text-primary-foreground"
          : "border-border bg-surface text-foreground-secondary hover:border-primary/40",
      )}
    >
      {children}
    </button>
  );
}

function TableSkeleton() {
  return (
    <div className="card overflow-hidden" role="status" aria-label="Loading customers">
      {Array.from({ length: 6 }, (_, i) => (
        <div key={i} className="flex items-center gap-4 border-b border-border px-4 py-4 last:border-0">
          <div className="h-4 w-1/3 animate-pulse rounded bg-surface-muted" />
          <div className="h-4 w-1/4 animate-pulse rounded bg-surface-muted" />
        </div>
      ))}
    </div>
  );
}
