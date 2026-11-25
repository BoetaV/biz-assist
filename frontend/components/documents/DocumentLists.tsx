"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { Banknote, ChevronRight, FileText, Plus, Receipt } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { DataTable, Pagination } from "@/components/data/DataTable";
import { StatusBadge } from "@/components/documents/StatusBadge";
import { EmptyState } from "@/components/layout/EmptyState";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { SearchInput } from "@/components/ui/SearchInput";
import { api, queryKeys, type DocumentListParams } from "@/lib/api";
import { formatDate, formatZAR } from "@/lib/format";
import { useDebounced } from "@/lib/hooks";
import type { InvoiceListItem, QuoteListItem } from "@/lib/schemas";
import { cn } from "@/lib/utils";

const PAGE_SIZE = 50;

function Tabs<T extends string>({
  tabs,
  value,
  onChange,
  label,
}: {
  tabs: { value: T; label: string }[];
  value: T;
  onChange: (v: T) => void;
  label: string;
}) {
  return (
    <div role="tablist" aria-label={label} className="-mx-4 flex gap-1 overflow-x-auto px-4 sm:mx-0 sm:px-0">
      <div className="inline-flex shrink-0 rounded-xl border border-border bg-surface p-1">
        {tabs.map((t) => (
          <button
            key={t.value}
            role="tab"
            type="button"
            aria-selected={value === t.value}
            onClick={() => onChange(t.value)}
            className={cn(
              "h-8 shrink-0 rounded-lg px-3 text-sm font-medium whitespace-nowrap",
              value === t.value ? "bg-primary-soft text-primary-strong" : "text-foreground-secondary hover:text-foreground",
            )}
          >
            {t.label}
          </button>
        ))}
      </div>
    </div>
  );
}

function SummaryTile({ label, value, sub, tone }: { label: string; value: string; sub?: string; tone?: "danger" }) {
  return (
    <div className="card p-4">
      <p className="text-sm text-muted">{label}</p>
      <p className={cn("money mt-1 text-xl font-semibold sm:text-2xl", tone === "danger" && "text-danger-text")}>{value}</p>
      {sub && <p className="mt-0.5 text-xs text-muted">{sub}</p>}
    </div>
  );
}

// --- Invoices -------------------------------------------------------------------------

type InvoiceTab = "all" | "unpaid" | "overdue" | "draft" | "paid" | "void";
const INVOICE_TABS: { value: InvoiceTab; label: string }[] = [
  { value: "all", label: "All" },
  { value: "unpaid", label: "Unpaid" },
  { value: "overdue", label: "Overdue" },
  { value: "draft", label: "Drafts" },
  { value: "paid", label: "Paid" },
  { value: "void", label: "Void" },
];

export function InvoicesView() {
  const router = useRouter();
  const params = useSearchParams();
  const choosingForPayment = params.get("payment") === "1";
  const [tab, setTab] = useState<InvoiceTab>(choosingForPayment ? "unpaid" : "all");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const q = useDebounced(search.trim());

  // "+ New > Invoice" links here with ?new=1 on older bookmarks: go straight to the editor.
  useEffect(() => {
    if (params.get("new") === "1") router.replace("/invoices/new");
  }, [params, router]);

  const listParams: DocumentListParams = {
    q: q || undefined,
    status: tab === "all" ? undefined : tab,
    sort: tab === "unpaid" || tab === "overdue" ? "due_date" : "-issue_date",
    limit: PAGE_SIZE,
    offset,
  };
  const list = useQuery({
    queryKey: queryKeys.invoiceList(listParams),
    queryFn: () => api.invoices.list(listParams),
    placeholderData: keepPreviousData,
  });
  const summary = useQuery({ queryKey: queryKeys.invoiceSummary(), queryFn: () => api.invoices.summary() });
  const anyInvoices = useQuery({
    queryKey: queryKeys.invoiceList({ limit: 1 }),
    queryFn: () => api.invoices.list({ limit: 1 }),
  });

  const columns = useMemo<ColumnDef<InvoiceListItem, unknown>[]>(
    () => [
      {
        id: "number",
        header: "Invoice",
        cell: ({ row: { original: i } }) => (
          <span className="block">
            <span className="money block font-medium text-foreground">{i.number ?? "Draft"}</span>
            <span className="block text-xs text-muted">{formatDate(i.issue_date)}</span>
          </span>
        ),
      },
      {
        id: "customer",
        header: "Customer",
        cell: ({ row: { original: i } }) => <span className="block max-w-56 truncate text-foreground">{i.customer_name}</span>,
      },
      {
        id: "due",
        header: "Due",
        meta: { className: "whitespace-nowrap" },
        cell: ({ row: { original: i } }) => (
          <span className={cn("text-foreground-secondary", i.days_overdue > 0 && "text-danger-text")}>
            {formatDate(i.due_date)}
            {i.days_overdue > 0 && <span className="block text-xs">{i.days_overdue} days late</span>}
          </span>
        ),
      },
      {
        id: "total",
        header: "Total",
        meta: { align: "right", className: "hidden lg:table-cell" },
        cell: ({ row: { original: i } }) => <span className="money text-foreground-secondary">{formatZAR(i.total)}</span>,
      },
      {
        id: "balance",
        header: "Balance",
        meta: { align: "right" },
        cell: ({ row: { original: i } }) => (
          <span className="money font-semibold">{i.status === "void" ? "—" : formatZAR(i.balance)}</span>
        ),
      },
      {
        id: "status",
        header: "Status",
        cell: ({ row: { original: i } }) => <StatusBadge status={i.status} />,
      },
    ],
    [],
  );

  const s = summary.data;
  const data = list.data;
  const empty = anyInvoices.data?.total === 0;

  return (
    <>
      <PageHeader
        title="Invoices"
        description="Tax invoices, payments and who still owes you."
        actions={
          <Button asChild>
            <Link href="/invoices/new">
              <Plus aria-hidden /> New invoice
            </Link>
          </Button>
        }
      />

      {empty ? (
        <EmptyState
          icon={Receipt}
          title="No invoices yet"
          description="Create your first invoice in under a minute, or turn an accepted quote into one."
          action={
            <Button asChild>
              <Link href="/invoices/new">
                <Plus aria-hidden /> New invoice
              </Link>
            </Button>
          }
        />
      ) : (
        <>
          {choosingForPayment && (
            <p className="mb-4 flex items-center gap-2 rounded-2xl border border-primary/20 bg-primary-soft px-4 py-3 text-sm text-primary-strong">
              <Banknote className="size-4 shrink-0" aria-hidden />
              Choose the invoice the payment is for.
            </p>
          )}
          {s && (
            <section aria-label="Summary" className="mb-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
              <SummaryTile label="Outstanding" value={formatZAR(s.outstanding, { whole: true })} sub={`${s.unpaid_count} unpaid`} />
              <SummaryTile
                label="Overdue"
                value={formatZAR(s.overdue, { whole: true })}
                sub={`${s.overdue_count} invoice${s.overdue_count === 1 ? "" : "s"}`}
                tone={s.overdue_count > 0 ? "danger" : undefined}
              />
              <SummaryTile label="Paid, last 30 days" value={formatZAR(s.paid_last_30_days, { whole: true })} />
              <SummaryTile label="Drafts" value={String(s.draft_count)} sub="not yet sent" />
            </section>
          )}

          <div className="mb-4 flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
            <SearchInput
              value={search}
              onChange={(v) => {
                setSearch(v);
                setOffset(0);
              }}
              placeholder="Search invoice number or customer"
              label="Search invoices"
              className="w-full lg:max-w-sm"
            />
            <Tabs
              tabs={INVOICE_TABS}
              value={tab}
              onChange={(t) => {
                setTab(t);
                setOffset(0);
              }}
              label="Filter invoices"
            />
          </div>

          {data && data.total === 0 ? (
            <p className="card px-5 py-10 text-center text-sm text-muted">
              {q ? <>No invoices match &ldquo;{q}&rdquo;.</> : "Nothing here."}
            </p>
          ) : (
            <DataTable
              data={data?.items ?? []}
              columns={columns}
              getRowId={(i) => i.id}
              onRowClick={(i) => router.push(`/invoices/${i.id}`)}
              caption="Invoices"
              loading={list.isFetching && !list.isLoading}
              renderCard={(i) => (
                <span className="flex items-center gap-3">
                  <span className="min-w-0 flex-1">
                    <span className="flex items-center justify-between gap-2">
                      <span className="truncate font-medium">{i.customer_name}</span>
                      <span className="money shrink-0 font-semibold">
                        {i.status === "void" ? formatZAR(i.total) : formatZAR(i.balance)}
                      </span>
                    </span>
                    <span className="mt-1 flex items-center justify-between gap-2">
                      <span className="truncate text-[13px] text-muted">
                        <span className="money">{i.number ?? "Draft"}</span> · due {formatDate(i.due_date)}
                      </span>
                      <StatusBadge status={i.status} />
                    </span>
                  </span>
                  <ChevronRight className="size-5 shrink-0 text-muted" aria-hidden />
                </span>
              )}
            />
          )}
          {data && data.total > 0 && (
            <Pagination total={data.total} limit={PAGE_SIZE} offset={offset} onChange={setOffset} noun="invoices" />
          )}
        </>
      )}
    </>
  );
}

// --- Quotes ---------------------------------------------------------------------------

type QuoteTab = "all" | "draft" | "open" | "expired" | "declined" | "converted";
const QUOTE_TABS: { value: QuoteTab; label: string }[] = [
  { value: "all", label: "All" },
  { value: "open", label: "Awaiting" },
  { value: "draft", label: "Drafts" },
  { value: "expired", label: "Expired" },
  { value: "declined", label: "Declined" },
  { value: "converted", label: "Invoiced" },
];

export function QuotesView() {
  const router = useRouter();
  const params = useSearchParams();
  const [tab, setTab] = useState<QuoteTab>("all");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const q = useDebounced(search.trim());

  useEffect(() => {
    if (params.get("new") === "1") router.replace("/quotes/new");
  }, [params, router]);

  const listParams: DocumentListParams = {
    q: q || undefined,
    status: tab === "all" ? undefined : tab,
    limit: PAGE_SIZE,
    offset,
  };
  const list = useQuery({
    queryKey: queryKeys.quoteList(listParams),
    queryFn: () => api.quotes.list(listParams),
    placeholderData: keepPreviousData,
  });
  const anyQuotes = useQuery({ queryKey: queryKeys.quoteList({ limit: 1 }), queryFn: () => api.quotes.list({ limit: 1 }) });

  const columns = useMemo<ColumnDef<QuoteListItem, unknown>[]>(
    () => [
      {
        id: "number",
        header: "Quote",
        cell: ({ row: { original: x } }) => (
          <span className="block">
            <span className="money block font-medium text-foreground">{x.number ?? "Draft"}</span>
            <span className="block text-xs text-muted">{formatDate(x.issue_date)}</span>
          </span>
        ),
      },
      {
        id: "customer",
        header: "Customer",
        cell: ({ row: { original: x } }) => <span className="block max-w-64 truncate">{x.customer_name}</span>,
      },
      {
        id: "valid",
        header: "Valid until",
        meta: { className: "whitespace-nowrap" },
        cell: ({ row: { original: x } }) => <span className="text-foreground-secondary">{formatDate(x.valid_until)}</span>,
      },
      {
        id: "total",
        header: "Total",
        meta: { align: "right" },
        cell: ({ row: { original: x } }) => <span className="money font-semibold">{formatZAR(x.total)}</span>,
      },
      {
        id: "status",
        header: "Status",
        cell: ({ row: { original: x } }) => <StatusBadge status={x.status} />,
      },
    ],
    [],
  );

  const data = list.data;
  const empty = anyQuotes.data?.total === 0;

  return (
    <>
      <PageHeader
        title="Quotes"
        description="Price jobs fast and turn accepted quotes into invoices in one tap."
        actions={
          <Button asChild>
            <Link href="/quotes/new">
              <Plus aria-hidden /> New quote
            </Link>
          </Button>
        }
      />
      {empty ? (
        <EmptyState
          icon={FileText}
          title="No quotes yet"
          description="Quote from your saved products in seconds. When the customer says yes, it becomes an invoice in one tap."
          action={
            <Button asChild>
              <Link href="/quotes/new">
                <Plus aria-hidden /> New quote
              </Link>
            </Button>
          }
        />
      ) : (
        <>
          <div className="mb-4 flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
            <SearchInput
              value={search}
              onChange={(v) => {
                setSearch(v);
                setOffset(0);
              }}
              placeholder="Search quote number or customer"
              label="Search quotes"
              className="w-full lg:max-w-sm"
            />
            <Tabs
              tabs={QUOTE_TABS}
              value={tab}
              onChange={(t) => {
                setTab(t);
                setOffset(0);
              }}
              label="Filter quotes"
            />
          </div>
          {data && data.total === 0 ? (
            <p className="card px-5 py-10 text-center text-sm text-muted">
              {q ? <>No quotes match &ldquo;{q}&rdquo;.</> : "Nothing here."}
            </p>
          ) : (
            <DataTable
              data={data?.items ?? []}
              columns={columns}
              getRowId={(x) => x.id}
              onRowClick={(x) => router.push(`/quotes/${x.id}`)}
              caption="Quotes"
              loading={list.isFetching && !list.isLoading}
              renderCard={(x) => (
                <span className="flex items-center gap-3">
                  <span className="min-w-0 flex-1">
                    <span className="flex items-center justify-between gap-2">
                      <span className="truncate font-medium">{x.customer_name}</span>
                      <span className="money shrink-0 font-semibold">{formatZAR(x.total)}</span>
                    </span>
                    <span className="mt-1 flex items-center justify-between gap-2">
                      <span className="truncate text-[13px] text-muted">
                        <span className="money">{x.number ?? "Draft"}</span> · valid to {formatDate(x.valid_until)}
                      </span>
                      <StatusBadge status={x.status} />
                    </span>
                  </span>
                  <ChevronRight className="size-5 shrink-0 text-muted" aria-hidden />
                </span>
              )}
            />
          )}
          {data && data.total > 0 && (
            <Pagination total={data.total} limit={PAGE_SIZE} offset={offset} onChange={setOffset} noun="quotes" />
          )}
        </>
      )}
    </>
  );
}
