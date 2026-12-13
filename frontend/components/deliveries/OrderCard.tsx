"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Loader2, Truck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useSession } from "@/components/layout/AppShell";
import { SlideOver } from "@/components/layout/SlideOver";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Field } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { ApiError, api, queryKeys } from "@/lib/api";
import { formatZAR } from "@/lib/format";
import type { Invoice, Order } from "@/lib/schemas";
import { RefundPanel } from "@/components/documents/Refunds";
import { DeliveryBadge } from "./parts";

const qtyText = (q: string) => q.replace(".", ",");
const errText = (e: unknown) => (e instanceof ApiError ? e.userMessage : "Something went wrong. Please try again.");

/** Delivery and "is this order finished?" for one invoice. */
export function OrderCard({ invoice }: { invoice: Invoice }) {
  const { business } = useSession();
  const isAdmin = business.role === "owner" || business.role === "admin";
  const canEdit = business.role !== "accountant";
  const qc = useQueryClient();
  const toast = useToast();
  const [creating, setCreating] = useState(false);
  const [confirmCredit, setConfirmCredit] = useState(false);
  const [refunding, setRefunding] = useState(false);
  // Payments and credits change the order too, so they're part of the key.
  const q = useQuery({ queryKey: [...queryKeys.order(invoice.id), invoice.status, invoice.balance], queryFn: () => api.deliveries.order(invoice.id) });

  const credit = useMutation({
    mutationFn: () => api.deliveries.creditShortfall(invoice.id),
    onSuccess: (cn) => {
      void qc.invalidateQueries({ queryKey: queryKeys.invoices });
      void qc.invalidateQueries({ queryKey: queryKeys.deliveries });
      setConfirmCredit(false);
      toast(`${cn.number} issued for ${formatZAR(cn.total)}`);
    },
    onError: (e) => {
      setConfirmCredit(false);
      toast(errText(e), "error");
    },
  });

  const o = q.data;
  if (!o || (o.notes.length === 0 && ["void", "credited"].includes(invoice.status))) return null;
  const canDeliver = canEdit && o.state !== "closed" && o.remaining.length > 0 && !["void", "credited"].includes(invoice.status);

  return (
    <Card>
      <CardHeader
        title="Delivery"
        action={
          canDeliver ? (
            <Button variant="ghost" size="sm" onClick={() => setCreating(true)}>
              {o.notes.length ? "Deliver more" : "Delivery note"}
            </Button>
          ) : undefined
        }
      />
      <CardBody className="flex flex-col gap-3 text-sm">
        {o.state === "closed" && (
          <p className="flex items-center gap-2 rounded-xl bg-success-soft px-3 py-2.5 font-medium text-success-text">
            <CheckCircle2 className="size-4 shrink-0" aria-hidden />
            Order closed: invoiced, delivered and paid
          </p>
        )}
        {o.notes.length === 0 ? (
          <p className="text-muted">No delivery note yet. Make one if goods are being delivered.</p>
        ) : (
          <ul className="flex flex-col gap-1">
            {o.notes.map((n) => (
              <li key={n.id}>
                <Link href={`/deliveries/${n.id}`} className="-mx-2 flex items-center justify-between gap-3 rounded-lg px-2 py-1.5 hover:bg-surface-muted">
                  <span className="money font-medium">{n.number}</span>
                  <DeliveryBadge note={n} />
                </Link>
              </li>
            ))}
          </ul>
        )}
        {o.shortfall.length > 0 && (
          <div className="rounded-xl bg-warning-soft px-3 py-3 text-warning-text">
            <p className="font-semibold">Not delivered</p>
            <ul className="mt-1">
              {o.shortfall.map((l) => (
                <li key={l.document_line_id}>
                  {qtyText(l.qty)} × {l.description.split("\n")[0]}
                </li>
              ))}
            </ul>
            {canEdit && (
              <div className="mt-3 flex flex-wrap gap-2">
                {isAdmin && o.credit_total && invoice.status !== "paid" && (
                  <Button size="sm" onClick={() => setConfirmCredit(true)}>
                    Credit {formatZAR(o.credit_total)}
                  </Button>
                )}
                {isAdmin && o.credit_total && invoice.status === "paid" && (
                  <Button size="sm" onClick={() => setRefunding(true)}>
                    Refund {formatZAR(o.credit_total)}
                  </Button>
                )}
                <Button size="sm" variant="outline" onClick={() => setCreating(true)}>
                  Deliver the rest
                </Button>
              </div>
            )}
          </div>
        )}
      </CardBody>

      <CreateNotePanel key={o.remaining.map((r) => r.qty).join()} invoice={invoice} order={o} open={creating} onOpenChange={setCreating} />
      {o.credit_total && (
        <RefundPanel
          invoice={invoice}
          open={refunding}
          onOpenChange={setRefunding}
          shortfall={{ amount: o.credit_total, goods: o.shortfall.map((l) => `${qtyText(l.qty)} × ${l.description.split("\n")[0]}`).join(", ") }}
        />
      )}
      <ConfirmDialog
        open={confirmCredit}
        onOpenChange={setConfirmCredit}
        tone="primary"
        title={`Issue a credit note for ${o.credit_total ? formatZAR(o.credit_total) : ""}?`}
        description={`For goods that weren't delivered: ${o.shortfall.map((l) => `${qtyText(l.qty)} × ${l.description.split("\n")[0]}`).join(", ")}. Credit notes can't be undone.`}
        confirmLabel="Issue credit note"
        pending={credit.isPending}
        onConfirm={() => credit.mutate()}
      />
    </Card>
  );
}

function CreateNotePanel({
  invoice,
  order,
  open,
  onOpenChange,
}: {
  invoice: Invoice;
  order: Order;
  open: boolean;
  onOpenChange: (o: boolean) => void;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const router = useRouter();
  const [qty, setQty] = useState<Record<string, string>>(() =>
    Object.fromEntries(order.remaining.map((r) => [r.document_line_id, qtyText(r.qty)])),
  );
  const [address, setAddress] = useState(invoice.customer.address ?? "");
  const [instructions, setInstructions] = useState("");

  const lines = order.remaining.map((r) => ({ ...r, value: Number((qty[r.document_line_id] ?? "0").replace(",", ".") || "0") }));
  const bad = lines.some((l) => !Number.isFinite(l.value) || l.value < 0 || l.value > Number(l.qty));
  const chosen = lines.filter((l) => l.value > 0);

  const create = useMutation({
    mutationFn: () =>
      api.deliveries.create(invoice.id, {
        lines: chosen.map((l) => ({ document_line_id: l.document_line_id, qty: String(l.value) })),
        deliver_to: address.trim() || null,
        instructions: instructions.trim() || null,
      }),
    onSuccess: (n) => {
      void qc.invalidateQueries({ queryKey: queryKeys.deliveries });
      onOpenChange(false);
      toast(`${n.number} is ready. Print it or send the link to your driver.`);
      router.push(`/deliveries/${n.id}`);
    },
    onError: (e) => toast(errText(e), "error"),
  });

  return (
    <SlideOver
      open={open}
      onOpenChange={onOpenChange}
      title="New delivery note"
      description={`From ${invoice.number}. Set labour and other services to 0.`}
      footer={
        <Button className="w-full" onClick={() => create.mutate()} disabled={create.isPending || bad || chosen.length === 0}>
          {create.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <Truck aria-hidden />}
          Make delivery note
        </Button>
      }
    >
      <div className="flex flex-col gap-4">
        <ul className="flex flex-col gap-3">
          {lines.map((l) => {
            const id = `dn-${l.document_line_id}`;
            const over = !Number.isFinite(l.value) || l.value < 0 || l.value > Number(l.qty);
            return (
              <li key={l.document_line_id} className="flex items-center gap-3">
                <label htmlFor={id} className="min-w-0 flex-1 text-sm">
                  <span className="line-clamp-2">{l.description}</span>
                  <span className={over ? "text-xs font-medium text-danger-text" : "text-xs text-muted"}>
                    {over ? `At most ${qtyText(l.qty)}` : `${qtyText(l.qty)} to deliver`}
                  </span>
                </label>
                <Input
                  id={id}
                  inputMode="decimal"
                  className="money w-24 text-right"
                  aria-invalid={over}
                  value={qty[l.document_line_id] ?? ""}
                  onChange={(e) => setQty((s) => ({ ...s, [l.document_line_id]: e.target.value }))}
                />
              </li>
            );
          })}
        </ul>
        <Field label="Deliver to" htmlFor="dn-address">
          <Textarea id="dn-address" rows={3} value={address} onChange={(e) => setAddress(e.target.value)} />
        </Field>
        <Field label="Instructions for the driver" htmlFor="dn-instructions" optional>
          <Textarea id="dn-instructions" rows={2} value={instructions} onChange={(e) => setInstructions(e.target.value)} placeholder="e.g. Ask for Nomsa at gate 2" />
        </Field>
      </div>
    </SlideOver>
  );
}
