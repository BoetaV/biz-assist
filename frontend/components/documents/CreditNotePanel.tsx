"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Loader2, Plus, Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { useSession } from "@/components/layout/AppShell";
import { SlideOver } from "@/components/layout/SlideOver";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { ApiError, api, queryKeys } from "@/lib/api";
import { formatZAR, parseMoneyInput } from "@/lib/format";
import type { Invoice } from "@/lib/schemas";
import { calculateTotals } from "@/lib/totals";

type Row = { key: string; description: string; qty: string; price: string; vat: boolean };

function fromInvoice(inv: Invoice): Row[] {
  return inv.lines.map((l) => ({
    key: l.id,
    description: l.description,
    qty: l.qty.replace(".", ","),
    price: l.unit_price.replace(".", ","),
    vat: Number(l.vat_rate) > 0,
  }));
}

/**
 * Issue a credit note against an invoice. Starts from the invoice's own lines; remove or
 * reduce them to credit part of it. Capped at what's still owed.
 */
export function CreditNotePanel({
  invoice,
  open,
  onOpenChange,
}: {
  invoice: Invoice;
  open: boolean;
  onOpenChange: (o: boolean) => void;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const router = useRouter();
  const { business } = useSession();
  const [rows, setRows] = useState<Row[]>([]);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setRows(fromInvoice(invoice));
      setReason("");
      setError(null);
    }
  }, [open, invoice]);

  const totals = useMemo(
    () =>
      calculateTotals(
        rows.map((r) => ({
          qty: r.qty,
          unitPrice: parseMoneyInput(r.price) ?? "0",
          discountPct: "",
          vatRate: business.vat_registered && r.vat ? 15 : 0,
        })),
      ),
    [rows, business.vat_registered],
  );
  const tooMuch = Number(totals.total) > Number(invoice.balance);
  const rowsOk = rows.length > 0 && rows.every((r) => r.description.trim() && parseMoneyInput(r.price) !== null && Number(r.qty.replace(",", ".")) > 0);
  const valid = rowsOk && !tooMuch && Number(totals.total) > 0 && reason.trim().length >= 3;

  const update = (key: string, patch: Partial<Row>) => setRows((rs) => rs.map((r) => (r.key === key ? { ...r, ...patch } : r)));

  const issue = useMutation({
    mutationFn: () =>
      api.invoices.issueCreditNote(invoice.id, {
        reason: reason.trim(),
        lines: rows.map((r) => ({
          product_id: null,
          description: r.description.trim(),
          unit: null,
          qty: r.qty.replace(",", "."),
          unit_price: parseMoneyInput(r.price)!,
          discount_pct: "0",
          vat_applicable: r.vat,
        })),
      }),
    onSuccess: (cn) => {
      void qc.invalidateQueries({ queryKey: queryKeys.invoices });
      void qc.invalidateQueries({ queryKey: ["debtors"] });
      toast(`${cn.number} issued for ${formatZAR(cn.total)}`);
      onOpenChange(false);
      router.push(`/credit-notes/${cn.id}`);
    },
    onError: (err) => setError(err instanceof ApiError ? err.userMessage : "Couldn't issue the credit note."),
  });

  return (
    <SlideOver
      open={open}
      onOpenChange={onOpenChange}
      title="Issue credit note"
      description={`Against ${invoice.number} · ${formatZAR(invoice.balance)} still owed`}
      className="sm:w-[520px]"
      footer={
        <>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button variant="danger" type="submit" form="cn-form" disabled={!valid || issue.isPending}>
            {issue.isPending && <Loader2 className="animate-spin" aria-hidden />}
            Credit {formatZAR(totals.total)}
          </Button>
        </>
      }
    >
      <form
        id="cn-form"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          e.stopPropagation();
          if (valid) issue.mutate();
        }}
        className="flex flex-col gap-4"
      >
        <p className="rounded-xl bg-surface-muted px-4 py-3 text-[13px] text-foreground-secondary">
          The credit note gets its own number ({business.credit_note_prefix}-…) and reduces what {invoice.customer.name}{" "}
          owes. Keep only what you&apos;re crediting: remove lines or lower the quantity or price.
        </p>

        <ul className="flex flex-col gap-3">
          {rows.map((r, i) => (
            <li key={r.key} className="rounded-2xl border border-border p-3">
              <label className="sr-only" htmlFor={`cn-desc-${i}`}>
                Line {i + 1} description
              </label>
              <Textarea
                id={`cn-desc-${i}`}
                rows={1}
                value={r.description}
                onChange={(e) => update(r.key, { description: e.target.value })}
                className="field-sizing-content min-h-10 resize-none py-2"
              />
              <div className="mt-2 grid grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)_auto] items-end gap-2">
                <label className="flex flex-col gap-1 text-xs text-muted">
                  Qty
                  <Input value={r.qty} onChange={(e) => update(r.key, { qty: e.target.value })} inputMode="decimal" className="money text-right" />
                </label>
                <label className="flex flex-col gap-1 text-xs text-muted">
                  Unit price{business.vat_registered ? " excl. VAT" : ""}
                  <Input value={r.price} onChange={(e) => update(r.key, { price: e.target.value })} inputMode="decimal" className="money text-right" />
                </label>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  onClick={() => setRows((rs) => rs.filter((x) => x.key !== r.key))}
                  aria-label={`Remove line ${i + 1}`}
                  className="text-muted hover:bg-danger-soft hover:text-danger-text"
                >
                  <Trash2 />
                </Button>
              </div>
              {business.vat_registered && (
                <label className="mt-2 flex items-center gap-2 text-xs text-foreground-secondary">
                  <input type="checkbox" checked={r.vat} onChange={(e) => update(r.key, { vat: e.target.checked })} className="size-4 accent-[var(--primary-strong)]" />
                  VAT 15%
                </label>
              )}
            </li>
          ))}
        </ul>
        <Button
          type="button"
          variant="secondary"
          className="self-start"
          onClick={() =>
            setRows((rs) => [...rs, { key: Math.random().toString(36).slice(2), description: "Credit", qty: "1", price: "", vat: true }])
          }
        >
          <Plus aria-hidden /> Add a line
        </Button>

        <dl className="ml-auto flex w-full max-w-xs flex-col gap-1 border-t border-border pt-3 text-sm">
          {business.vat_registered && (
            <>
              <div className="flex justify-between">
                <dt className="text-muted">Excl. VAT</dt>
                <dd className="money">{formatZAR(totals.subtotal)}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-muted">VAT</dt>
                <dd className="money">{formatZAR(totals.vatTotal)}</dd>
              </div>
            </>
          )}
          <div className="flex justify-between text-base font-semibold">
            <dt>Credit total</dt>
            <dd className="money">{formatZAR(totals.total)}</dd>
          </div>
          {tooMuch && (
            <p role="alert" className="text-[13px] text-danger-text">
              More than the {formatZAR(invoice.balance)} still owed. Refunds of money already paid aren&apos;t supported yet.
            </p>
          )}
        </dl>

        <Field label="Reason" htmlFor="cn-reason" hint="Printed on the credit note, e.g. 'Returned 2 taps' or 'Overcharged labour'.">
          <Textarea id="cn-reason" rows={2} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} />
        </Field>

        {error && (
          <p role="alert" className="rounded-xl bg-danger-soft px-4 py-3 text-sm text-danger-text">
            {error}
          </p>
        )}
      </form>
    </SlideOver>
  );
}
