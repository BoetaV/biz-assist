"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import { useEffect, useState } from "react";
import { SlideOver } from "@/components/layout/SlideOver";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { useWhatsAppConfig, waitUntilSent } from "@/components/whatsapp/useWhatsApp";
import { ApiError, api, queryKeys } from "@/lib/api";
import { formatZAR, parseMoneyInput } from "@/lib/format";
import type { Invoice, PaymentMethod } from "@/lib/schemas";
import { cn } from "@/lib/utils";

export const PAYMENT_METHODS: { value: PaymentMethod; label: string }[] = [
  { value: "eft", label: "EFT" },
  { value: "cash", label: "Cash" },
  { value: "card", label: "Card" },
  { value: "payment_link", label: "Payment link" },
  { value: "other", label: "Other" },
];

function today(): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Johannesburg" }).format(new Date());
}

export function RecordPaymentPanel({
  invoice,
  open,
  onOpenChange,
}: {
  invoice: Invoice;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const [amount, setAmount] = useState("");
  const [method, setMethod] = useState<PaymentMethod>("eft");
  const [reference, setReference] = useState("");
  const [paidAt, setPaidAt] = useState(today());
  const [error, setError] = useState<string | null>(null);
  const config = useWhatsAppConfig();
  // A receipt is business-initiated (a template), so it needs the customer's WhatsApp consent.
  const canReceipt = !!config.data?.enabled && !!invoice.customer.phone_whatsapp && invoice.customer.whatsapp_opt_in;
  const [receipt, setReceipt] = useState(true);

  useEffect(() => {
    if (open) {
      setReceipt(true);
      setAmount(invoice.balance.replace(".", ","));
      setMethod("eft");
      setReference("");
      setPaidAt(today());
      setError(null);
    }
  }, [open, invoice.balance]);

  const parsed = parseMoneyInput(amount);
  const tooMuch = parsed !== null && Number(parsed) > Number(invoice.balance);
  const valid = parsed !== null && Number(parsed) > 0 && !tooMuch && paidAt <= today();

  const save = useMutation({
    mutationFn: () =>
      api.invoices.recordPayment(invoice.id, {
        amount: parsed!,
        method,
        reference: reference.trim() || null,
        paid_at: paidAt,
      }),
    onSuccess: (inv) => {
      qc.setQueryData(queryKeys.invoice(inv.id), inv);
      void qc.invalidateQueries({ queryKey: queryKeys.invoices });
      toast(inv.status === "paid" ? `${inv.number} is paid in full` : `Payment of ${formatZAR(parsed!)} recorded`);
      onOpenChange(false);
      if (canReceipt && receipt) {
        const before = new Set(invoice.payments.map((p) => p.id));
        const added = inv.payments.find((p) => !before.has(p.id));
        if (added) void sendReceipt(added.id);
      }
    },
    onError: (err) => setError(err instanceof ApiError ? err.userMessage : "Couldn't record the payment."),
  });

  const sendReceipt = async (paymentId: string) => {
    try {
      const m = await waitUntilSent(await api.whatsapp.send({ kind: "receipt", id: paymentId }));
      void qc.invalidateQueries({ queryKey: ["whatsapp"] });
      if (m.status === "failed") toast(`Receipt not sent: ${m.error ?? "WhatsApp refused it."}`, "error");
      else toast("Receipt sent on WhatsApp");
    } catch (err) {
      toast(err instanceof ApiError ? `Receipt not sent: ${err.userMessage}` : "Receipt not sent", "error");
    }
  };

  return (
    <SlideOver
      open={open}
      onOpenChange={onOpenChange}
      title="Record payment"
      description={`${invoice.number} · ${invoice.customer.name} · ${formatZAR(invoice.balance)} owed`}
      footer={
        <>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button type="submit" form="payment-form" disabled={!valid || save.isPending}>
            {save.isPending && <Loader2 className="animate-spin" aria-hidden />}
            Record {parsed && valid ? formatZAR(parsed) : "payment"}
          </Button>
        </>
      }
    >
      <form
        id="payment-form"
        onSubmit={(e) => {
          e.preventDefault();
          e.stopPropagation(); // portal: don't submit any surrounding form
          if (valid) save.mutate();
        }}
        className="flex flex-col gap-4"
        noValidate
      >
        <Field
          label="Amount received"
          htmlFor="pay-amount"
          error={tooMuch ? `More than the ${formatZAR(invoice.balance)} owed` : parsed === null && amount ? "Enter an amount" : undefined}
        >
          <div className="relative">
            <span className="pointer-events-none absolute top-1/2 left-3.5 -translate-y-1/2 text-sm text-muted">R</span>
            <Input
              id="pay-amount"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              inputMode="decimal"
              aria-invalid={tooMuch || undefined}
              aria-describedby="pay-amount-msg"
              className="money pl-8 text-lg"
              autoFocus
            />
          </div>
        </Field>

        <fieldset>
          <legend className="mb-1.5 text-sm font-medium">Method</legend>
          <div className="flex flex-wrap gap-2">
            {PAYMENT_METHODS.map((m) => (
              <label
                key={m.value}
                className={cn(
                  "inline-flex h-10 cursor-pointer items-center rounded-xl border px-3.5 text-sm font-medium has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-primary",
                  method === m.value
                    ? "border-primary-strong bg-primary-soft text-primary-strong"
                    : "border-border bg-surface text-foreground-secondary",
                )}
              >
                <input
                  type="radio"
                  name="method"
                  value={m.value}
                  checked={method === m.value}
                  onChange={() => setMethod(m.value)}
                  className="sr-only"
                />
                {m.label}
              </label>
            ))}
          </div>
        </fieldset>

        <div className="grid grid-cols-2 gap-4">
          <Field label="Date received" htmlFor="pay-date" error={paidAt > today() ? "Can't be in the future" : undefined}>
            <Input id="pay-date" type="date" max={today()} value={paidAt} onChange={(e) => setPaidAt(e.target.value)} />
          </Field>
          <Field label="Reference" htmlFor="pay-ref" optional>
            <Input id="pay-ref" value={reference} onChange={(e) => setReference(e.target.value)} maxLength={100} placeholder="Bank ref." />
          </Field>
        </div>

        {canReceipt && (
          <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-border p-3 text-sm">
            <input
              type="checkbox"
              checked={receipt}
              onChange={(e) => setReceipt(e.target.checked)}
              className="mt-0.5 size-4 accent-[var(--primary-strong)]"
            />
            <span>
              <span className="block font-medium">Send a thank-you receipt on WhatsApp</span>
              <span className="block text-xs text-muted">
                To {invoice.customer.name}, with the amount received and what&apos;s still owing.
              </span>
            </span>
          </label>
        )}

        {error && (
          <p role="alert" className="rounded-xl bg-danger-soft px-4 py-3 text-sm text-danger-text">
            {error}
          </p>
        )}
      </form>
    </SlideOver>
  );
}
