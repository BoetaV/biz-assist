"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { SlideOver } from "@/components/layout/SlideOver";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { ApiError, api, queryKeys } from "@/lib/api";
import { formatDate, formatZAR, parseMoneyInput } from "@/lib/format";
import type { Invoice, Refund, RefundKind } from "@/lib/schemas";
import { PAYMENT_METHODS } from "./RecordPaymentPanel";

const errText = (e: unknown) => (e instanceof ApiError ? e.userMessage : "Something went wrong. Please try again.");
const SELECT = "h-11 w-full rounded-xl border border-border bg-surface px-3 text-[15px] sm:h-10 sm:text-sm";
const KIND: Record<RefundKind, string> = {
  refund: "Refund",
  chargeback: "Chargeback",
  bank_reversal: "Reversed by the bank",
};
const today = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Johannesburg" }).format(new Date());

function useRefunds(invoice: Invoice) {
  return useQuery({
    queryKey: [...queryKeys.refunds(invoice.id), invoice.status, invoice.balance],
    queryFn: () => api.refunds.list(invoice.id),
  });
}

function useRefresh() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: queryKeys.invoices });
    void qc.invalidateQueries({ queryKey: queryKeys.deliveries });
    void qc.invalidateQueries({ queryKey: ["refunds"] });
  };
}

/** Money that went back on this invoice. Hidden until there is some. */
export function RefundsCard({ invoice, canEdit }: { invoice: Invoice; canEdit: boolean }) {
  const q = useRefunds(invoice);
  if (!q.data?.refunds.length) return null;
  return (
    <Card>
      <CardHeader title="Refunds and reversals" />
      <CardBody>
        <ul className="flex flex-col divide-y divide-border text-sm">
          {q.data.refunds.map((r) => (
            <RefundRow key={r.id} r={r} canEdit={canEdit} />
          ))}
        </ul>
      </CardBody>
    </Card>
  );
}

function RefundRow({ r, canEdit }: { r: Refund; canEdit: boolean }) {
  const toast = useToast();
  const refresh = useRefresh();
  const done = (after: Refund) => {
    refresh();
    toast(
      after.status === "succeeded"
        ? "Refund confirmed"
        : after.status === "failed"
          ? "Marked as not refunded"
          : "Yoco hasn't finished it yet. Check again later.",
    );
  };
  const onError = (e: unknown) => {
    refresh();
    toast(errText(e), "error");
  };
  const retry = useMutation({ mutationFn: () => api.refunds.retry(r.id), onSuccess: done, onError });
  const settle = useMutation({ mutationFn: (ok: boolean) => api.refunds.settle(r.id, ok), onSuccess: done, onError });
  const busy = retry.isPending || settle.isPending;
  return (
    <li className="py-2.5 first:pt-0 last:pb-0">
      <div className="flex items-start justify-between gap-3">
        <span className="min-w-0">
          <span className="block font-medium">
            {KIND[r.kind]}
            {r.status === "pending" && <span className="ml-2 rounded-full bg-warning-soft px-2 py-0.5 text-[11px] font-semibold text-warning-text">Waiting for Yoco</span>}
            {r.status === "failed" && <span className="ml-2 rounded-full bg-danger-soft px-2 py-0.5 text-[11px] font-semibold text-danger-text">Didn&apos;t go through</span>}
          </span>
          <span className="block text-xs text-muted">
            {formatDate(r.effective_on ?? r.created_at)} · {r.failure_reason ?? r.reason}
          </span>
          {r.credit_note_id && (
            <Link href={`/credit-notes/${r.credit_note_id}`} className="text-xs font-medium text-primary-strong hover:underline">
              Credit note
            </Link>
          )}
        </span>
        <span className={r.status === "failed" ? "money text-muted line-through" : "money font-semibold"}>-{formatZAR(r.amount)}</span>
      </div>
      {r.status === "pending" && canEdit && (
        <div className="mt-2 flex flex-col gap-2 rounded-xl bg-surface-muted p-3 text-xs text-foreground-secondary">
          <p>The invoice changes once Yoco confirms. That&apos;s usually automatic.</p>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="outline" onClick={() => retry.mutate()} disabled={busy}>
              {retry.isPending && <Loader2 className="animate-spin" aria-hidden />} Check with Yoco
            </Button>
            <Button size="sm" variant="ghost" onClick={() => settle.mutate(true)} disabled={busy}>
              My Yoco app shows it
            </Button>
            <Button size="sm" variant="ghost" onClick={() => settle.mutate(false)} disabled={busy}>
              It wasn&apos;t refunded
            </Button>
          </div>
        </div>
      )}
    </li>
  );
}

type Props = {
  invoice: Invoice;
  open: boolean;
  onOpenChange: (o: boolean) => void;
  /** Refunding goods that never arrived: the amount is fixed and the order closes with it. */
  shortfall?: { amount: string; goods: string };
};

export function RefundPanel(props: Props) {
  const q = useRefunds(props.invoice);
  // Remount when opened or when the refundable amounts change, so the form starts fresh.
  const key = `${props.open}-${q.data?.payments.map((p) => p.refundable).join() ?? ""}`;
  return (
    <SlideOver
      open={props.open}
      onOpenChange={props.onOpenChange}
      title={props.shortfall ? "Refund what wasn't delivered" : "Refund or reversed payment"}
      description={`On ${props.invoice.number}`}
    >
      {q.data ? <RefundForm key={key} {...props} options={q.data.payments} /> : <div className="h-40 animate-pulse rounded-xl bg-surface-muted" aria-busy aria-label="Loading payments" />}
    </SlideOver>
  );
}

function RefundForm({ invoice, onOpenChange, shortfall, options }: Props & { options: { payment_id: string; refundable: string; automatic: boolean }[] }) {
  const toast = useToast();
  const refresh = useRefresh();
  const need = shortfall ? Number(shortfall.amount) : 0.01;
  const usable = options.filter((o) => Number(o.refundable) >= need);
  const [paymentId, setPaymentId] = useState(usable.at(-1)?.payment_id ?? "");
  const option = usable.find((o) => o.payment_id === paymentId);
  const [kind, setKind] = useState<RefundKind>("refund");
  const [owes, setOwes] = useState<"" | "credit" | "reopen">(shortfall ? "credit" : "");
  const [amount, setAmount] = useState((shortfall?.amount ?? option?.refundable ?? "").replace(".", ","));
  const [reason, setReason] = useState(shortfall ? `Not delivered: ${shortfall.goods}`.slice(0, 400) : "");
  const [through, setThrough] = useState(option?.automatic ?? false);
  const [when, setWhen] = useState(today());

  const parsed = parseMoneyInput(amount);
  const tooMuch = parsed !== null && option !== undefined && Number(parsed) > Number(option.refundable);
  const viaYoco = kind === "refund" && through && !!option?.automatic;
  const outcome = kind === "refund" ? owes : "reopen";
  const payment = invoice.payments.find((p) => p.id === paymentId);

  const save = useMutation({
    mutationFn: () =>
      api.refunds.create(invoice.id, {
        payment_id: paymentId,
        kind,
        outcome: outcome as "credit" | "reopen",
        amount: parsed ?? "0",
        reason: reason.trim(),
        through_provider: viaYoco,
        for_shortfall: !!shortfall,
        effective_on: viaYoco ? null : when,
      }),
    onSuccess: (r) => {
      refresh();
      onOpenChange(false);
      toast(
        r.status === "pending"
          ? "Sent to Yoco. The invoice updates when they confirm it."
          : kind === "refund"
            ? `Refund of ${formatZAR(r.amount)} recorded`
            : `${invoice.number} is owed again`,
      );
    },
    onError: (e) => {
      refresh();
      toast(errText(e), "error");
    },
  });

  if (!usable.length) {
    return <p className="text-sm text-foreground-secondary">{shortfall ? "No single payment on this invoice is large enough. Record the refund in parts from the invoice menu." : "Every payment on this invoice was already returned."}</p>;
  }

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
      className="flex flex-col gap-4"
    >
      {!shortfall && (
        <Field label="What happened?" htmlFor="rf-kind">
          <select id="rf-kind" className={SELECT} value={kind} onChange={(e) => setKind(e.target.value as RefundKind)}>
            <option value="refund">I&apos;m giving the money back</option>
            <option value="chargeback">The customer disputed the card payment (chargeback)</option>
            <option value="bank_reversal">The bank reversed or bounced the payment</option>
          </select>
        </Field>
      )}
      {usable.length > 1 && (
        <Field label="Which payment?" htmlFor="rf-payment">
          <select
            id="rf-payment"
            className={SELECT}
            value={paymentId}
            onChange={(e) => {
              const o = usable.find((x) => x.payment_id === e.target.value);
              setPaymentId(e.target.value);
              setThrough(o?.automatic ?? false);
              if (!shortfall && o) setAmount(o.refundable.replace(".", ","));
            }}
          >
            {usable.map((o) => {
              const p = invoice.payments.find((x) => x.id === o.payment_id);
              return (
                <option key={o.payment_id} value={o.payment_id}>
                  {p ? `${formatDate(p.paid_at)}, ${PAYMENT_METHODS.find((m) => m.value === p.method)?.label}: ` : ""}
                  {formatZAR(o.refundable)} left
                </option>
              );
            })}
          </select>
        </Field>
      )}
      <Field
        label="Amount"
        htmlFor="rf-amount"
        error={tooMuch ? `At most ${formatZAR(option!.refundable)}` : undefined}
        hint={payment && !shortfall ? `${formatZAR(option!.refundable)} of this payment can be returned` : undefined}
      >
        <Input id="rf-amount" inputMode="decimal" className="money" value={amount} readOnly={!!shortfall} onChange={(e) => setAmount(e.target.value)} />
      </Field>

      {kind === "refund" && !shortfall && (
        <fieldset>
          <legend className="mb-1.5 text-sm font-medium">Does the customer still owe this amount?</legend>
          {(
            [
              ["credit", "No", "Goods returned, job cancelled or overcharged. A credit note is issued with the refund."],
              ["reopen", "Yes", "For example, they'll pay again another way. The invoice is open again."],
            ] as const
          ).map(([value, label, help]) => (
            <label key={value} className="flex cursor-pointer items-start gap-3 rounded-xl px-3 py-2.5 text-sm has-checked:bg-primary-soft">
              <input type="radio" name="rf-owes" value={value} checked={owes === value} onChange={() => setOwes(value)} className="mt-0.5 size-4 accent-primary" />
              <span>
                <span className="font-medium">{label}</span>
                <span className="block text-muted">{help}</span>
              </span>
            </label>
          ))}
        </fieldset>
      )}
      {kind !== "refund" && <p className="rounded-xl bg-warning-soft px-3 py-2.5 text-sm text-warning-text">The invoice will be owed again. To fight a chargeback, download the evidence pack from the invoice menu and send it to Yoco, PayFast or your bank.</p>}

      {kind === "refund" && option?.automatic && (
        <label className="flex items-start gap-3 text-sm">
          <input type="checkbox" checked={through} onChange={(e) => setThrough(e.target.checked)} className="mt-0.5 size-4 accent-primary" />
          <span>
            <span className="font-medium">Send the money back through Yoco now</span>
            <span className="block text-muted">Untick this if you already refunded it in the Yoco app.</span>
          </span>
        </label>
      )}
      {kind === "refund" && !viaYoco && (
        <p className="rounded-xl bg-surface-muted px-3 py-2.5 text-sm text-foreground-secondary">
          {payment?.provider === "payfast" ? "Refund it in your PayFast dashboard first, then record it here." : "Biz-Assist doesn't move this money. Pay the customer back first, then record it here."}
        </p>
      )}
      {!viaYoco && (
        <Field label="Date" htmlFor="rf-date">
          <Input id="rf-date" type="date" max={today()} min={payment?.paid_at} value={when} onChange={(e) => setWhen(e.target.value)} />
        </Field>
      )}
      <Field label="Reason" htmlFor="rf-reason" hint={outcome === "credit" ? "Shown on the credit note" : undefined}>
        <Textarea id="rf-reason" rows={2} maxLength={400} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. 2 bags returned damaged" />
      </Field>
      <Button type="submit" disabled={save.isPending || !option || parsed === null || Number(parsed) <= 0 || tooMuch || !outcome || reason.trim().length < 3 || (!viaYoco && !when)}>
        {save.isPending && <Loader2 className="animate-spin" aria-hidden />}
        {viaYoco ? `Refund ${parsed ? formatZAR(parsed) : ""} through Yoco` : kind === "refund" ? "Record refund" : "Reopen invoice"}
      </Button>
    </form>
  );
}
