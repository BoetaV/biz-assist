"use client";

import { useQuery } from "@tanstack/react-query";
import { Download, Loader2 } from "lucide-react";
import { useMemo, useState } from "react";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { ApiError, api, queryKeys } from "@/lib/api";
import { formatDate, formatZAR } from "@/lib/format";
import type { ExportKind, VatSummary } from "@/lib/schemas";
import { periodFor, type PeriodPreset } from "@/lib/periods";
import { cn } from "@/lib/utils";

type Preset = PeriodPreset | "custom";

const PRESETS: { id: Preset; label: string }[] = [
  { id: "this-month", label: "This month" },
  { id: "last-month", label: "Last month" },
  { id: "vat-period", label: "Last 2 months" },
  { id: "this-year", label: "This year" },
  { id: "custom", label: "Custom" },
];

const EXPORTS: { kind: ExportKind; label: string; help: string }[] = [
  { kind: "invoices", label: "Invoices", help: "One row per invoice, with VAT and balance" },
  { kind: "invoice-lines", label: "Invoice lines", help: "Every line with its VAT rate" },
  { kind: "credit-notes", label: "Credit notes", help: "Issued in the period" },
  { kind: "payments", label: "Payments", help: "Money received, by date" },
  { kind: "customers", label: "Customers", help: "All customers (not limited to the period)" },
];

const count = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

function rate(r: string) {
  return `${Number(r)}%`;
}

function VatCard({ s }: { s: VatSummary }) {
  return (
    <Card>
      <CardHeader
        title="Output VAT"
        description={`${formatDate(s.start)} to ${formatDate(s.end)} · ${count(s.invoice_count, "invoice")}, ${count(s.credit_note_count, "credit note")}`}
      />
      <CardBody className="flex flex-col gap-5">
        {!s.vat_registered && (
          <p className="rounded-xl bg-warning-soft px-4 py-3 text-sm text-warning-text">
            This business isn&apos;t VAT registered, so its invoices carry no VAT.
          </p>
        )}
        <dl className="grid gap-4 sm:grid-cols-3">
          {[
            ["Standard-rated supplies (excl. VAT)", s.standard_rated_net],
            ["Zero-rated supplies", s.zero_rated_net],
            ["Output VAT", s.output_vat],
          ].map(([label, value]) => (
            <div key={label} className="rounded-xl bg-surface-muted p-4">
              <dt className="text-sm text-foreground-secondary">{label}</dt>
              <dd className="money mt-1 text-2xl font-semibold tracking-tight">{formatZAR(value!)}</dd>
            </div>
          ))}
        </dl>

        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <caption className="sr-only">VAT by rate</caption>
            <thead>
              <tr className="border-b border-border text-left text-foreground-secondary">
                <th scope="col" className="py-2 pr-4 font-medium"></th>
                <th scope="col" className="py-2 pr-4 font-medium">Rate</th>
                <th scope="col" className="py-2 pr-4 text-right font-medium">Excl. VAT</th>
                <th scope="col" className="py-2 pr-4 text-right font-medium">VAT</th>
                <th scope="col" className="py-2 text-right font-medium">Incl. VAT</th>
              </tr>
            </thead>
            <tbody>
              {[
                ...s.supplies.map((r) => ({ ...r, kind: "Invoices", sign: 1 })),
                ...s.credits.map((r) => ({ ...r, kind: "Credit notes", sign: -1 })),
              ].map((r, i) => (
                <tr key={i} className="border-b border-border/60">
                  <th scope="row" className="py-2 pr-4 text-left font-medium">{r.kind}</th>
                  <td className="py-2 pr-4">{rate(r.rate)}</td>
                  {[r.net, r.vat, r.gross].map((v, j) => (
                    <td key={j} className="money py-2 pr-4 text-right last:pr-0">
                      {formatZAR(r.sign < 0 ? `-${v}` : v)}
                    </td>
                  ))}
                </tr>
              ))}
              {s.supplies.length + s.credits.length === 0 && (
                <tr>
                  <td colSpan={5} className="py-4 text-center text-muted">
                    No invoices or credit notes in this period.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        <p className="text-xs text-muted">
          Invoice basis: invoices count in the month they&apos;re dated, credit notes reduce VAT in the month they&apos;re
          issued; drafts and void invoices are left out. Biz-Assist doesn&apos;t record purchases, so input VAT comes
          from your own records.
        </p>
      </CardBody>
    </Card>
  );
}

export function AccountingView() {
  const toast = useToast();
  const [preset, setPreset] = useState<Preset>("vat-period");
  const [custom, setCustom] = useState<[string, string]>(() => periodFor("this-month"));
  const [start, end] = useMemo(() => (preset === "custom" ? custom : periodFor(preset)), [preset, custom]);
  const valid = Boolean(start && end && start <= end);
  const vat = useQuery({ queryKey: queryKeys.vat(start, end), queryFn: () => api.accounting.vat(start, end), enabled: valid });
  const [downloading, setDownloading] = useState<ExportKind | null>(null);

  const download = async (kind: ExportKind) => {
    setDownloading(kind);
    try {
      await api.accounting.exportCsv(kind, start, end);
    } catch (e) {
      toast(e instanceof ApiError ? e.userMessage : "Download failed", "error");
    } finally {
      setDownloading(null);
    }
  };

  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader title="Accounting" description="VAT for the period, and spreadsheets for your accountant or bookkeeping software." />

      <div className="mb-5 flex flex-col gap-3">
        <div role="group" aria-label="Period" className="flex flex-wrap gap-2">
          {PRESETS.map((p) => (
            <button
              key={p.id}
              type="button"
              aria-pressed={preset === p.id}
              onClick={() => setPreset(p.id)}
              className={cn(
                "rounded-full border px-3.5 py-1.5 text-sm font-medium",
                preset === p.id
                  ? "border-primary bg-primary-soft text-primary-strong"
                  : "border-border bg-surface text-foreground-secondary hover:bg-surface-muted",
              )}
            >
              {p.label}
            </button>
          ))}
        </div>
        {preset === "custom" && (
          <div className="flex flex-wrap gap-3">
            <Field label="From" htmlFor="from">
              <Input id="from" type="date" value={custom[0]} onChange={(e) => setCustom([e.target.value, custom[1]])} />
            </Field>
            <Field label="To" htmlFor="to" error={valid ? undefined : "The end is before the start"}>
              <Input id="to" type="date" value={custom[1]} onChange={(e) => setCustom([custom[0], e.target.value])} />
            </Field>
          </div>
        )}
      </div>

      <div className="flex flex-col gap-5">
        {vat.isPending && valid ? (
          <div className="card h-72 animate-pulse" aria-busy aria-label="Working out VAT" />
        ) : vat.isError ? (
          <p className="card p-5 text-sm text-danger-text">
            {vat.error instanceof ApiError ? vat.error.userMessage : "Couldn't work out VAT."}
          </p>
        ) : vat.data ? (
          <VatCard s={vat.data} />
        ) : null}

        <Card>
          <CardHeader title="Exports" description="CSV files that open in Excel and import into Sage, Xero or QuickBooks." />
          <ul className="divide-y divide-border">
            {EXPORTS.map((e) => (
              <li key={e.kind} className="flex items-center gap-3 px-5 py-3.5">
                <span className="min-w-0 flex-1">
                  <span className="block font-medium">{e.label}</span>
                  <span className="block text-sm text-muted">{e.help}</span>
                </span>
                <Button variant="outline" size="sm" disabled={!valid || downloading !== null} onClick={() => void download(e.kind)}>
                  {downloading === e.kind ? <Loader2 className="animate-spin" aria-hidden /> : <Download aria-hidden />}
                  CSV
                </Button>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </div>
  );
}
