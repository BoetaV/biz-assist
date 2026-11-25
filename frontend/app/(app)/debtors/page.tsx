"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BellRing, CheckCheck, ChevronRight, FileText, HandCoins, Loader2, MessageCircle, Settings2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { AgeingBar } from "@/components/charts/AgeingBar";
import { openReminderInWhatsApp, reminderToast } from "@/components/documents/useSendReminder";
import { useWhatsAppConfig, waitUntilSent } from "@/components/whatsapp/useWhatsApp";
import { useSession } from "@/components/layout/AppShell";
import { EmptyState } from "@/components/layout/EmptyState";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { useToast } from "@/components/ui/toast";
import { ApiError, api, queryKeys } from "@/lib/api";
import { formatDate, formatZAR } from "@/lib/format";
import type { Ageing, Reminder } from "@/lib/schemas";
import { cn } from "@/lib/utils";

const BUCKETS: { key: keyof Ageing; label: string }[] = [
  { key: "current", label: "Current" },
  { key: "d30", label: "1–30 days" },
  { key: "d60", label: "31–60 days" },
  { key: "d90", label: "61–90 days" },
  { key: "d120", label: "90+ days" },
];

const TONE_LABEL = { friendly: "Friendly", firm: "Firm", final: "Final" } as const;

export default function DebtorsPage() {
  const report = useQuery({ queryKey: queryKeys.ageing, queryFn: api.debtors.ageing });
  const reminders = useQuery({ queryKey: queryKeys.reminders("due"), queryFn: () => api.reminders.list("due") });
  const skipped = useQuery({ queryKey: queryKeys.reminders("skipped"), queryFn: () => api.reminders.list("skipped") });
  const r = report.data;

  return (
    <>
      <PageHeader
        title="Debtors"
        description="Who owes you, for how long, and who to remind today."
        actions={
          <Button asChild variant="outline">
            <Link href="/settings#reminders">
              <Settings2 aria-hidden /> Reminder rules
            </Link>
          </Button>
        }
      />

      {r && Number(r.totals.total) === 0 ? (
        <EmptyState
          icon={HandCoins}
          title="Nobody owes you anything"
          description="Unpaid sent invoices show up here, grouped by how late they are, with reminders ready to send."
          action={
            <Button asChild>
              <Link href="/invoices/new">New invoice</Link>
            </Button>
          }
        />
      ) : (
        <div className="grid grid-cols-[minmax(0,1fr)] gap-4 xl:grid-cols-[minmax(0,1fr)_400px] xl:items-start">
          <div className="flex flex-col gap-4">
            {r && (
              <section aria-label="Totals" className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                <Tile label="Total owed" value={formatZAR(r.totals.total, { whole: true })} />
                <Tile
                  label="Overdue"
                  value={formatZAR(r.totals.overdue, { whole: true })}
                  danger={Number(r.totals.overdue) > 0}
                />
                <Tile label="Customers owing" value={String(r.customers.length)} className="col-span-2 sm:col-span-1" />
              </section>
            )}

            <Card>
              <CardHeader title="Age analysis" description={r ? `As at ${formatDate(r.as_of)}, by days past due date` : undefined} />
              <CardBody>
                {r ? (
                  <AgeingBar data={BUCKETS.map((b) => ({ bucket: b.label, amount: Number(r.totals[b.key]) }))} />
                ) : (
                  <div className="h-40 animate-pulse rounded-xl bg-surface-muted" />
                )}
              </CardBody>
            </Card>

            {r && r.customers.length > 0 && (
              <Card>
                <CardHeader title="By customer" description="Most overdue first" />
                {/* Desktop table */}
                <div className="mt-3 hidden overflow-x-auto md:block">
                  <table className="w-full text-sm">
                    <caption className="sr-only">Amount owed per customer by age</caption>
                    <thead>
                      <tr className="border-y border-border bg-surface-muted/60 text-xs font-semibold tracking-wide text-muted uppercase">
                        <th scope="col" className="px-4 py-2.5 text-left">Customer</th>
                        {BUCKETS.map((b) => (
                          <th key={b.key} scope="col" className="px-3 py-2.5 text-right whitespace-nowrap">
                            {b.label}
                          </th>
                        ))}
                        <th scope="col" className="px-4 py-2.5 text-right">Total</th>
                      </tr>
                    </thead>
                    <tbody>
                      {r.customers.map((c) => (
                        <tr key={c.customer_id} className="border-b border-border last:border-0 hover:bg-surface-muted/60">
                          <td className="px-4 py-3">
                            <Link href={`/customers/${c.customer_id}/statement`} className="font-medium hover:underline">
                              {c.name}
                            </Link>
                            <span className="block text-xs text-muted">
                              {c.invoices} invoice{c.invoices === 1 ? "" : "s"}
                              {c.days_overdue > 0 && ` · oldest ${c.days_overdue} days late`}
                            </span>
                          </td>
                          {BUCKETS.map((b) => {
                            const v = Number(c.ageing[b.key]);
                            return (
                              <td
                                key={b.key}
                                className={cn(
                                  "money px-3 py-3 text-right",
                                  v === 0 ? "text-muted" : b.key === "current" ? "" : "font-medium text-danger-text",
                                )}
                              >
                                {v === 0 ? "–" : formatZAR(c.ageing[b.key], { whole: true })}
                              </td>
                            );
                          })}
                          <td className="money px-4 py-3 text-right font-semibold">{formatZAR(c.ageing.total)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {/* Phone cards */}
                <ul className="mt-2 flex flex-col divide-y divide-border px-2 pb-2 md:hidden">
                  {r.customers.map((c) => (
                    <li key={c.customer_id}>
                      <Link href={`/customers/${c.customer_id}/statement`} className="flex items-center gap-3 rounded-xl px-3 py-3">
                        <span className="min-w-0 flex-1">
                          <span className="block truncate font-medium">{c.name}</span>
                          <span className="block text-xs text-muted">
                            {Number(c.ageing.overdue) > 0 ? (
                              <span className="text-danger-text">{formatZAR(c.ageing.overdue)} overdue · {c.days_overdue} days</span>
                            ) : (
                              "Not overdue"
                            )}
                          </span>
                        </span>
                        <span className="money font-semibold">{formatZAR(c.ageing.total)}</span>
                        <ChevronRight className="size-5 text-muted" aria-hidden />
                      </Link>
                    </li>
                  ))}
                </ul>
              </Card>
            )}
          </div>

          <div className="flex flex-col gap-4 xl:sticky xl:top-20">
            <RemindersCard reminders={reminders.data} loading={reminders.isLoading} />
            <CallInsteadCard reminders={skipped.data} />
          </div>
        </div>
      )}
    </>
  );
}

function Tile({ label, value, danger, className }: { label: string; value: string; danger?: boolean; className?: string }) {
  return (
    <div className={cn("card p-4", className)}>
      <p className="text-sm text-muted">{label}</p>
      <p className={cn("money mt-1 text-xl font-semibold sm:text-2xl", danger && "text-danger-text")}>{value}</p>
    </div>
  );
}

function RemindersCard({ reminders, loading }: { reminders: Reminder[] | undefined; loading: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [expanded, setExpanded] = useState<string | null>(null);
  const config = useWhatsAppConfig();
  const viaApi = config.data?.enabled ?? false;
  const { business } = useSession();
  const sendNow = useMutation({
    mutationFn: async (id: string) => waitUntilSent(await api.whatsapp.send({ kind: "reminder", id })),
    onSuccess: (m) => {
      void qc.invalidateQueries({ queryKey: ["reminders"] });
      void qc.invalidateQueries({ queryKey: ["whatsapp"] });
      toast(...reminderToast(m));
    },
    onError: (e) => toast(e instanceof ApiError ? e.userMessage : "Couldn't send", "error"),
  });
  const mark = useMutation({
    mutationFn: ({ id, action }: { id: string; action: "sent" | "skip" | "reopen" }) => api.reminders.mark(id, action),
    onSuccess: (_, { action }) => {
      void qc.invalidateQueries({ queryKey: ["reminders"] });
      if (action !== "reopen") toast(action === "sent" ? "Marked as sent" : "Skipped");
    },
    onError: (e) => toast(e instanceof ApiError ? e.userMessage : "Couldn't update", "error"),
  });

  return (
    <Card>
      <CardHeader
        title="Reminders to send"
        description="Prepared every morning from your reminder rules"
        action={<BellRing className="size-5 text-muted" aria-hidden />}
      />
      <CardBody>
        {loading ? (
          <div className="h-24 animate-pulse rounded-xl bg-surface-muted" />
        ) : !reminders?.length ? (
          <p className="flex items-center gap-2 text-sm text-muted">
            <CheckCheck className="size-4 text-success" aria-hidden /> All caught up for today.
          </p>
        ) : (
          <ul className="flex flex-col gap-3">
            {reminders.map((r) => (
              <li key={r.id} className="rounded-2xl border border-border p-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="truncate font-medium">{r.customer_name}</p>
                    <p className="text-xs text-muted">
                      <Link href={`/invoices/${r.invoice_id}`} className="money hover:underline">
                        {r.invoice_number}
                      </Link>{" "}
                      · {formatZAR(r.balance)} · {r.days_overdue > 0 ? `${r.days_overdue} days late` : "not yet due"}
                    </p>
                  </div>
                  <span className="shrink-0 rounded-full bg-surface-muted px-2 py-0.5 text-[11px] font-semibold text-foreground-secondary">
                    {TONE_LABEL[r.tone]}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => setExpanded(expanded === r.id ? null : r.id)}
                  className={cn(
                    "mt-2 w-full rounded-xl bg-surface-muted px-3 py-2 text-left text-[13px] whitespace-pre-line text-foreground-secondary",
                    expanded !== r.id && "line-clamp-2",
                  )}
                  aria-expanded={expanded === r.id}
                >
                  {r.message}
                </button>
                {r.skip_reason && <p className="mt-1.5 text-xs text-warning-text">{r.skip_reason}</p>}
                <div className="mt-2 flex flex-wrap gap-2">
                  {viaApi ? (
                    <Button size="sm" onClick={() => sendNow.mutate(r.id)} disabled={sendNow.isPending}>
                      {sendNow.isPending && sendNow.variables === r.id ? (
                        <Loader2 className="animate-spin" aria-hidden />
                      ) : (
                        <MessageCircle aria-hidden />
                      )}
                      Send on WhatsApp
                    </Button>
                  ) : (
                    <Button
                      size="sm"
                      onClick={() => {
                        openReminderInWhatsApp(r);
                        mark.mutate({ id: r.id, action: "sent" });
                      }}
                    >
                      <MessageCircle aria-hidden /> Open in WhatsApp
                    </Button>
                  )}
                  <Button size="sm" variant="ghost" onClick={() => mark.mutate({ id: r.id, action: "sent" })}>
                    Mark sent
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => mark.mutate({ id: r.id, action: "skip" })}>
                    Skip
                  </Button>
                  <Button asChild size="sm" variant="ghost">
                    <Link href={`/customers/${r.customer_id}/statement`}>
                      <FileText aria-hidden /> Statement
                    </Link>
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        )}
        <p className="mt-4 text-xs text-muted">
          {!viaApi
            ? "WhatsApp opens with the message filled in; you press send. Connect the WhatsApp Business API in Settings to send automatically."
            : business.wa_auto_reminders
              ? "Automatic sending is on: reminders from your rules go out on WhatsApp every morning."
              : "Sent through WhatsApp with the invoice attached. You can switch on automatic sending in Settings."}
        </p>
      </CardBody>
    </Card>
  );
}

/** Reminders the system couldn't prepare for WhatsApp (no consent or number): phone them. */
function CallInsteadCard({ reminders }: { reminders: Reminder[] | undefined }) {
  const qc = useQueryClient();
  const weekAgo = Date.now() - 14 * 86400_000;
  // Only automatic skips (not ones you dismissed yourself), from the last two weeks.
  const items = (reminders ?? []).filter(
    (r) => r.skip_reason && r.skip_reason !== "Skipped by you" && new Date(r.created_at).getTime() > weekAgo,
  );
  const done = useMutation({
    mutationFn: (id: string) => api.reminders.mark(id, "sent"),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["reminders"] }),
  });
  if (!items.length) return null;
  return (
    <Card>
      <CardHeader title="Follow up another way" description="These customers can't get WhatsApp reminders" />
      <CardBody>
        <ul className="flex flex-col divide-y divide-border">
          {items.map((r) => (
            <li key={r.id} className="flex items-center gap-3 py-2.5 first:pt-0 last:pb-0">
              <span className="min-w-0 flex-1 text-sm">
                <span className="block truncate font-medium">{r.customer_name}</span>
                <span className="block text-xs text-muted">
                  {formatZAR(r.balance)} · {r.skip_reason}
                </span>
              </span>
              {r.phone_whatsapp && (
                <Button asChild size="sm" variant="outline">
                  <a href={`tel:${r.phone_whatsapp}`}>Call</a>
                </Button>
              )}
              <Button size="sm" variant="ghost" onClick={() => done.mutate(r.id)} aria-label={`Mark ${r.customer_name} as followed up`}>
                Done
              </Button>
            </li>
          ))}
        </ul>
      </CardBody>
    </Card>
  );
}
