"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CreditCard } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { useToast } from "@/components/ui/toast";
import { ApiError, api, queryKeys } from "@/lib/api";
import { formatWhen, formatZAR } from "@/lib/format";
import type { PaymentLink } from "@/lib/schemas";

const PROVIDER = { yoco: "Yoco", payfast: "PayFast" } as const;
const STATUS: Record<PaymentLink["status"], string> = {
  open: "Waiting for payment",
  paid: "Paid",
  superseded: "Replaced (amount changed)",
  attention: "Needs your attention",
};

/** Pay now links for one invoice, and online payments that need the owner (overpaid...). */
export function OnlinePaymentsCard({ invoiceId, canResolve }: { invoiceId: string; canResolve: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const links = useQuery({
    queryKey: queryKeys.paymentLinks(invoiceId),
    queryFn: () => api.payments.links(invoiceId),
    // An open link may be paid any moment: keep an eye on it.
    refetchInterval: (q) => (q.state.data?.some((l) => l.status === "open") ? 15_000 : false),
  });
  const resolve = useMutation({
    mutationFn: api.payments.resolve,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.paymentLinks(invoiceId) });
      void qc.invalidateQueries({ queryKey: queryKeys.paymentAttention });
      toast("Marked as dealt with");
    },
    onError: (e) => toast(e instanceof ApiError ? e.userMessage : "Couldn't update", "error"),
  });

  // Paid ones already show under Payments; superseded ones are history.
  const shown = (links.data ?? []).filter((l) => l.status === "open" || l.status === "attention");
  if (!shown.length) return null;
  return (
    <Card>
      <CardHeader title="Online payment" action={<CreditCard className="size-5 text-muted" aria-hidden />} />
      <CardBody>
        <ul className="flex flex-col gap-3 text-sm">
          {shown.map((l) => (
            <li key={l.id} className={l.status === "attention" ? "rounded-xl bg-warning-soft p-3" : ""}>
              <div className="flex items-center justify-between gap-3">
                <span className="font-medium">
                  {l.status === "attention" && <AlertTriangle className="mr-1 inline size-4 text-warning-text" aria-hidden />}
                  {STATUS[l.status]}
                </span>
                <span className="money">{formatZAR(l.amount_received ?? l.amount)}</span>
              </div>
              <p className="text-xs text-muted">
                {PROVIDER[l.provider]}
                {l.mode === "test" ? " (test mode)" : ""} · {formatWhen(l.paid_at ?? l.created_at)}
              </p>
              {l.note && <p className="mt-1 text-[13px] text-warning-text">{l.note}</p>}
              {l.status === "attention" && canResolve && (
                <Button size="sm" variant="outline" className="mt-2" onClick={() => resolve.mutate(l.id)} disabled={resolve.isPending}>
                  Mark as dealt with
                </Button>
              )}
            </li>
          ))}
        </ul>
      </CardBody>
    </Card>
  );
}
