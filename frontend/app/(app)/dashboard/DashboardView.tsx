"use client";

import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, ChevronRight, Circle, FileBarChart, Package, Plus, Receipt, Users } from "lucide-react";
import Link from "next/link";
import { AgeingBar } from "@/components/charts/AgeingBar";
import { DonutStat } from "@/components/charts/DonutStat";
import { KpiTile } from "@/components/charts/KpiTile";
import { RevenueChart } from "@/components/charts/RevenueChart";
import { StatusBadge } from "@/components/documents/StatusBadge";
import { useSession } from "@/components/layout/AppShell";
import { NeedsAttention } from "@/components/deliveries/NeedsAttention";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { api, queryKeys } from "@/lib/api";
import { formatDate, formatPercent, formatZAR } from "@/lib/format";
import type { Metrics } from "@/lib/schemas";
import { cn } from "@/lib/utils";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const MONTHS_LONG = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

function greeting() {
  const h = Number(
    new Intl.DateTimeFormat("en-ZA", { hour: "numeric", hourCycle: "h23", timeZone: "Africa/Johannesburg" }).format(new Date()),
  );
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

const month = (period: string) => MONTHS_LONG[Number(period.slice(5)) - 1] ?? period;

export function DashboardView() {
  const { me } = useSession();
  const dash = useQuery({ queryKey: queryKeys.dashboard, queryFn: api.reports.dashboard });
  const firstName = me.user.name.split(" ")[0];
  const m = dash.data?.metrics;

  return (
    <>
      <PageHeader
        title={`${greeting()}, ${firstName}`}
        description={m ? `${month(m.period)} so far, compared with the same days last month.` : "Here's how your business is doing."}
        actions={
          <Button asChild variant="outline" className="hidden sm:inline-flex">
            <Link href="/invoices/new">
              <Plus aria-hidden /> New invoice
            </Link>
          </Button>
        }
      />

      <NeedsAttention limit={4} />

      {dash.isLoading || !dash.data || !m ? (
        <DashboardSkeleton />
      ) : !dash.data.has_activity ? (
        <GettingStarted />
      ) : (
        <Overview m={m} />
      )}
    </>
  );
}

function Overview({ m }: { m: Metrics }) {
  const trend = m.trend.map((t) => ({
    month: MONTHS[Number(t.period.slice(5)) - 1] ?? t.period,
    invoiced: Number(t.invoiced),
    collected: Number(t.collected),
  }));
  const lastMonth = m.trend.at(-2)?.period;

  return (
    <>
      <section aria-label="Key figures" className="grid grid-cols-1 gap-4 min-[480px]:grid-cols-2 xl:grid-cols-4">
        <KpiTile
          label="Revenue (excl. VAT)"
          value={m.revenue}
          delta={m.change.revenue_mom}
          trend={m.trend.map((t) => Number(t.revenue))}
          note={m.change.revenue_mom === null ? "Nothing to compare with yet" : "vs same days last month"}
        />
        <KpiTile
          label="Cash collected"
          value={m.collected}
          delta={m.change.collected_mom}
          trend={m.trend.map((t) => Number(t.collected))}
          note={m.change.collected_mom === null ? "Nothing to compare with yet" : "vs same days last month"}
        />
        <KpiTile label="Owed to you" value={m.outstanding} note={`${m.dso_days ?? "–"} days to get paid on average (DSO)`} />
        <KpiTile
          label="Overdue"
          value={m.overdue}
          danger={Number(m.overdue) > 0}
          note={Number(m.overdue) > 0 ? "Remind customers from the Debtors page" : "Nothing overdue"}
        />
      </section>

      <div className="mt-4 grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader
            title="Invoiced vs collected"
            description="Last 12 months, incl. VAT"
            action={
              lastMonth && (
                <Button asChild variant="ghost" size="sm">
                  <Link href={`/reports/${lastMonth}`}>
                    <FileBarChart aria-hidden /> {month(lastMonth)} report
                  </Link>
                </Button>
              )
            }
          />
          <CardBody>
            <RevenueChart data={trend} />
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Collection rate" description="Collected ÷ invoiced, this month" />
          <CardBody className="flex flex-col items-center justify-center gap-4">
            {m.collection_rate === null ? (
              <p className="py-10 text-center text-sm text-muted">No invoices sent yet this month.</p>
            ) : (
              <DonutStat
                ratio={m.collection_rate}
                label="Collected"
                caption={`${formatZAR(m.collected, { whole: true })} of ${formatZAR(m.invoiced, { whole: true })}`}
              />
            )}
            <dl className="grid w-full grid-cols-2 gap-3 border-t border-border pt-4 text-center">
              <div>
                <dt className="text-xs text-muted">Quotes won</dt>
                <dd className="money text-lg font-semibold">
                  {m.quote_conversion === null ? "–" : formatPercent(m.quote_conversion)}
                </dd>
                <dd className="text-xs text-muted">of {m.quotes_sent} sent</dd>
              </div>
              <div>
                <dt className="text-xs text-muted">Average invoice</dt>
                <dd className="money text-lg font-semibold">{m.average_invoice ? formatZAR(m.average_invoice, { whole: true }) : "–"}</dd>
                <dd className="text-xs text-muted">{m.invoice_count} this month</dd>
              </div>
            </dl>
          </CardBody>
        </Card>
      </div>

      <div className="mt-4 grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-3">
        <RecentInvoices />
        <div className="flex flex-col gap-4">
          <Card>
            <CardHeader
              title="Who owes you"
              description="By days past due"
              action={
                <Button asChild variant="ghost" size="sm">
                  <Link href="/debtors">
                    Debtors <ChevronRight aria-hidden />
                  </Link>
                </Button>
              }
            />
            <CardBody>
              <AgeingBar
                data={[
                  { bucket: "Current", amount: Number(m.ageing.current) },
                  { bucket: "1–30", amount: Number(m.ageing.d30) },
                  { bucket: "31–60", amount: Number(m.ageing.d60) },
                  { bucket: "61–90", amount: Number(m.ageing.d90) },
                  { bucket: "90+", amount: Number(m.ageing.d120) },
                ]}
              />
            </CardBody>
          </Card>
          <Card>
            <CardHeader title="Top customers" description={`${month(m.period)} so far, excl. VAT`} />
            <CardBody>
              {m.top_customers.length === 0 ? (
                <p className="text-sm text-muted">No sales yet this month.</p>
              ) : (
                <ol className="grid grid-cols-[auto_1fr_auto] items-center gap-x-3 gap-y-3">
                  {m.top_customers.map((c, i) => (
                    <li key={c.name} className="contents text-sm">
                      <span className="money text-xs text-muted">{i + 1}</span>
                      <span className="min-w-0">
                        <span className="block truncate text-sm">{c.name}</span>
                        <span className="mt-1 block h-1.5 rounded-full bg-primary-soft" aria-hidden>
                          <span className="block h-full rounded-full bg-primary" style={{ width: `${(c.share ?? 0) * 100}%` }} />
                        </span>
                      </span>
                      <span className="money text-right text-sm font-semibold">{formatZAR(c.revenue, { whole: true })}</span>
                    </li>
                  ))}
                </ol>
              )}
            </CardBody>
          </Card>
        </div>
      </div>
    </>
  );
}

function RecentInvoices() {
  const list = useQuery({
    queryKey: queryKeys.invoiceList({ limit: 6 }),
    queryFn: () => api.invoices.list({ limit: 6 }),
  });
  return (
    <Card className="lg:col-span-2">
      <CardHeader
        title="Recent invoices"
        action={
          <Button asChild variant="ghost" size="sm">
            <Link href="/invoices">
              View all <ChevronRight aria-hidden />
            </Link>
          </Button>
        }
      />
      <ul className="mt-2 divide-y divide-border px-2 pb-2">
        {(list.data?.items ?? []).map((inv) => (
          <li key={inv.id}>
            <Link href={`/invoices/${inv.id}`} className="flex items-center gap-3 rounded-xl px-3 py-3 hover:bg-surface-muted">
              <span className="hidden size-9 shrink-0 place-items-center rounded-xl bg-primary-soft text-primary-strong sm:grid">
                <Receipt className="size-4" aria-hidden />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium text-foreground">{inv.customer_name}</span>
                <span className="block text-xs text-muted">
                  <span className="money">{inv.number ?? "Draft"}</span> · Due {formatDate(inv.due_date)}
                </span>
              </span>
              <span className="flex flex-col items-end gap-1">
                <span className="money text-sm font-semibold">{formatZAR(inv.total)}</span>
                <StatusBadge status={inv.status} />
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function GettingStarted() {
  const customers = useQuery({ queryKey: queryKeys.customerList({ limit: 1 }), queryFn: () => api.customers.list({ limit: 1 }) });
  const products = useQuery({
    queryKey: queryKeys.productList({ status: "all", limit: 1 }),
    queryFn: () => api.products.list({ status: "all", limit: 1 }),
  });
  const steps = [
    { done: (customers.data?.total ?? 0) > 0, title: "Add your customers", text: "One by one, or import your list from a spreadsheet.", href: "/customers?new=1", icon: Users },
    { done: (products.data?.total ?? 0) > 0, title: "Save what you sell", text: "Products and services with prices make quoting quick.", href: "/products?new=1", icon: Package },
    { done: false, title: "Send your first invoice", text: "VAT, numbering and a PDF are done for you.", href: "/invoices/new", icon: Receipt },
  ];
  return (
    <Card className="mx-auto max-w-2xl">
      <CardHeader title="Let's get you paid" description="Three steps and your dashboard comes to life." />
      <CardBody>
        <ol className="flex flex-col gap-2">
          {steps.map((s) => (
            <li key={s.title}>
              <Link href={s.href} className="flex items-center gap-4 rounded-2xl border border-border p-4 hover:bg-surface-muted">
                {s.done ? (
                  <CheckCircle2 className="size-6 shrink-0 text-success" aria-label="Done" />
                ) : (
                  <Circle className="size-6 shrink-0 text-border" aria-label="To do" />
                )}
                <span className="min-w-0 flex-1">
                  <span className={cn("block font-medium", s.done && "text-muted line-through")}>{s.title}</span>
                  <span className="block text-sm text-muted">{s.text}</span>
                </span>
                <s.icon className="size-5 shrink-0 text-muted" aria-hidden />
              </Link>
            </li>
          ))}
        </ol>
      </CardBody>
    </Card>
  );
}

function DashboardSkeleton() {
  return (
    <div role="status" aria-label="Loading dashboard" className="grid grid-cols-1 gap-4 min-[480px]:grid-cols-2 xl:grid-cols-4">
      {Array.from({ length: 4 }, (_, i) => (
        <div key={i} className="card h-32 animate-pulse" />
      ))}
      <div className="card h-80 animate-pulse min-[480px]:col-span-2 xl:col-span-3" />
      <div className="card h-80 animate-pulse" />
    </div>
  );
}
