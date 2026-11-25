"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Download, ExternalLink, Loader2, MessageCircle } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { DocumentPreviewFrame } from "@/components/documents/DocumentPreviewFrame";
import { LoadError, Loading } from "@/components/documents/DocumentPages";
import { useSession } from "@/components/layout/AppShell";
import { Button } from "@/components/ui/button";
import { Card, CardBody } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { useWhatsAppSend } from "@/components/whatsapp/useWhatsApp";
import { useToast } from "@/components/ui/toast";
import { ApiError, api, openPdfPath, queryKeys } from "@/lib/api";
import { formatDate, formatZAR } from "@/lib/format";
import { useDebounced } from "@/lib/hooks";

function iso(d: Date) {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Johannesburg" }).format(d);
}

function defaultStart() {
  const d = new Date();
  d.setMonth(d.getMonth() - 2, 1);
  return iso(d);
}

export default function StatementPage() {
  const { id } = useParams<{ id: string }>();
  const toast = useToast();
  const { business } = useSession();
  const [start, setStart] = useState(defaultStart);
  const [end, setEnd] = useState(() => iso(new Date()));
  const range = useDebounced({ start, end }, 300);
  const valid = range.start && range.end && range.start <= range.end;

  const wa = useWhatsAppSend();
  const customer = useQuery({ queryKey: queryKeys.customer(id), queryFn: () => api.customers.get(id) });
  const statement = useQuery({
    queryKey: queryKeys.statement(id, range.start, range.end),
    queryFn: () => api.debtors.statement(id, range),
    enabled: !!valid,
  });
  const html = useQuery({
    queryKey: [...queryKeys.statement(id, range.start, range.end), "html"],
    queryFn: () => api.debtors.statementHtml(id, range),
    enabled: !!valid,
    placeholderData: (p) => p,
  });

  if (customer.isLoading) return <Loading label="Loading…" />;
  if (customer.error || !customer.data) return <LoadError error={customer.error} back="/customers" noun="Customer" />;
  const c = customer.data;
  const st = statement.data;
  const qs = `start=${range.start}&end=${range.end}`;

  const pdf = (mode: "download" | "view") =>
    openPdfPath(`/customers/${id}/statement/pdf?${qs}`, mode, "statement").catch((e) =>
      toast(e instanceof ApiError ? e.userMessage : "PDF failed", "error"),
    );

  const shareText =
    st &&
    `Hi ${(c.contact_person ?? c.name).split(" ")[0]}, your statement from ${business.trading_name ?? business.name}: ` +
      `balance of ${formatZAR(st.closing_balance).replace(/\s/g, " ")} as at ${formatDate(st.end)}` +
      (Number(st.ageing.overdue) > 0 ? `, of which ${formatZAR(st.ageing.overdue).replace(/\s/g, " ")} is overdue` : "") +
      ".";

  return (
    <>
      <Link
        href={`/customers/${id}`}
        className="mb-3 inline-flex items-center gap-1.5 rounded-md text-sm font-medium text-foreground-secondary hover:text-foreground"
      >
        <ArrowLeft className="size-4" aria-hidden /> {c.name}
      </Link>
      <div className="mb-5 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight sm:text-2xl">Statement of account</h1>
          <p className="mt-1 text-sm text-foreground-secondary">{c.name}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {shareText && (
            <Button
              variant="outline"
              disabled={wa.pending || !valid}
              onClick={() =>
                wa.send(
                  { kind: "statement", id, start: range.start, end: range.end },
                  {
                    phone: c.whatsapp_opt_in ? c.phone_whatsapp : null,
                    message: (link) => shareText + (link ? `

View your statement: ${link}` : ""),
                    share: { kind: "statement", id },
                  },
                )
              }
            >
              {wa.pending ? <Loader2 className="animate-spin" aria-hidden /> : <MessageCircle aria-hidden />}
              {wa.enabled ? "Send on WhatsApp" : "WhatsApp"}
            </Button>
          )}
          <Button onClick={() => void pdf("download")} disabled={!valid}>
            <Download aria-hidden /> PDF
          </Button>
          <Button variant="ghost" size="icon" onClick={() => void pdf("view")} disabled={!valid} aria-label="Open PDF in a new tab">
            <ExternalLink />
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 xl:grid-cols-[minmax(0,1fr)_320px] xl:items-start">
        <DocumentPreviewFrame html={html.data} loading={html.isFetching} title="Statement preview" className="order-2 xl:order-1" />
        <div className="order-1 flex flex-col gap-4 xl:order-2">
          <Card>
            <CardBody className="grid grid-cols-2 gap-3">
              <Field label="From" htmlFor="st-start">
                <Input id="st-start" type="date" value={start} max={end} onChange={(e) => setStart(e.target.value)} />
              </Field>
              <Field label="To" htmlFor="st-end">
                <Input id="st-end" type="date" value={end} min={start} onChange={(e) => setEnd(e.target.value)} />
              </Field>
            </CardBody>
          </Card>
          {st && (
            <Card>
              <CardBody>
                <dl className="flex flex-col gap-2 text-sm">
                  <div className="flex justify-between">
                    <dt className="text-muted">Opening balance</dt>
                    <dd className="money">{formatZAR(st.opening_balance)}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-muted">Transactions</dt>
                    <dd>{st.lines.length}</dd>
                  </div>
                  <div className="flex justify-between border-t border-border pt-2 text-base font-semibold">
                    <dt>Balance owing</dt>
                    <dd className="money">{formatZAR(st.closing_balance)}</dd>
                  </div>
                  {Number(st.ageing.overdue) > 0 && (
                    <div className="flex justify-between text-danger-text">
                      <dt>Overdue</dt>
                      <dd className="money font-medium">{formatZAR(st.ageing.overdue)}</dd>
                    </div>
                  )}
                </dl>
                {!c.whatsapp_opt_in && (
                  <p className="mt-3 text-xs text-muted">
                    {c.name} hasn&apos;t agreed to WhatsApp messages, so WhatsApp will ask who to send it to.
                  </p>
                )}
              </CardBody>
            </Card>
          )}
        </div>
      </div>
    </>
  );
}
