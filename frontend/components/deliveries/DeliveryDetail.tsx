"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ClipboardCheck, Copy, Loader2, MapPin, MessageCircle, Printer, Truck } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { useSession } from "@/components/layout/AppShell";
import { SlideOver } from "@/components/layout/SlideOver";
import { useWhatsAppConfig } from "@/components/whatsapp/useWhatsApp";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Field } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { ApiError, api, openPdfPath, queryKeys } from "@/lib/api";
import { formatDate, formatWhen, whatsappMessageLink } from "@/lib/format";
import type { Delivery } from "@/lib/schemas";
import { DeliveryBadge, DeliveryImage } from "./parts";

const qtyText = (q: string) => q.replace(".", ",");
const errText = (e: unknown) => (e instanceof ApiError ? e.userMessage : "Something went wrong. Please try again.");
const HOW: Record<string, string> = {
  screen: "Signed on a phone",
  photo: "Photo of the signed page",
  office: "Recorded in the office",
};

export function DeliveryDetail() {
  const { id } = useParams<{ id: string }>();
  const { business } = useSession();
  const canEdit = business.role !== "accountant";
  const qc = useQueryClient();
  const toast = useToast();
  const wa = useWhatsAppConfig(canEdit);
  const [recording, setRecording] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [outcome, setOutcome] = useState("");
  const q = useQuery({ queryKey: queryKeys.delivery(id), queryFn: () => api.deliveries.get(id) });

  const saved = (message: string) => (n: Delivery) => {
    void qc.invalidateQueries({ queryKey: queryKeys.deliveries });
    qc.setQueryData(queryKeys.delivery(id), n);
    setRecording(false);
    setCancelling(false);
    toast(message);
  };
  const onError = (e: unknown) => toast(errText(e), "error");
  const dispatch = useMutation({ mutationFn: () => api.deliveries.dispatch(id), onSuccess: saved("Marked as on the way"), onError });
  const cancel = useMutation({ mutationFn: () => api.deliveries.cancel(id), onSuccess: saved("Delivery note cancelled"), onError });
  const resolve = useMutation({ mutationFn: () => api.deliveries.resolve(id, outcome.trim()), onSuccess: saved("Marked as sorted out"), onError });
  const send = useMutation({ mutationFn: () => api.deliveries.send(id), onSuccess: () => toast("Sent to the customer on WhatsApp"), onError });

  if (q.isPending) return <div className="card h-72 animate-pulse" aria-busy aria-label="Loading delivery note" />;
  if (q.isError) return <p className="card p-5 text-sm text-danger-text">{errText(q.error)}</p>;
  const n = q.data;
  const waiting = n.status === "issued" || n.status === "out_for_delivery";
  const driverText = `Delivery ${n.number} for ${n.customer_name}${n.deliver_to ? `, ${n.deliver_to.replace(/\n/g, ", ")}` : ""}. When you deliver, open this and let the customer sign: ${n.delivery_url}`;

  return (
    <>
      <Link href="/deliveries" className="mb-3 inline-flex items-center gap-1.5 rounded-md text-sm font-medium text-foreground-secondary hover:text-foreground">
        <ArrowLeft className="size-4" aria-hidden /> Deliveries
      </Link>
      <div className="mb-5 flex flex-wrap items-center gap-3">
        <h1 className="money text-[22px] font-semibold tracking-tight sm:text-2xl">{n.number}</h1>
        <DeliveryBadge note={n} />
        <div className="flex w-full flex-wrap gap-2 sm:ml-auto sm:w-auto">
          {canEdit && waiting && (
            <Button asChild>
              <a href={whatsappMessageLink(null, driverText)} target="_blank" rel="noopener noreferrer">
                <MessageCircle aria-hidden /> Send to driver
              </a>
            </Button>
          )}
          <Button variant="outline" onClick={() => void openPdfPath(`/delivery-notes/${n.id}/pdf`, "view", n.number).catch(onError)}>
            <Printer aria-hidden /> Print
          </Button>
          {canEdit && waiting && (
            <Button variant="outline" onClick={() => setRecording(true)}>
              <ClipboardCheck aria-hidden /> Record delivery
            </Button>
          )}
        </div>
      </div>

      {n.needs_check && n.status !== "disputed" && (
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-warning-soft px-5 py-4 text-sm text-warning-text">
          <p className="min-w-0 flex-1">
            <strong>Check the photo.</strong> If a quantity was changed by hand, correct it here. Otherwise confirm it as it is.
          </p>
          {canEdit && (
            <Button size="sm" onClick={() => setRecording(true)}>
              Confirm quantities
            </Button>
          )}
        </div>
      )}
      {n.status === "disputed" && (
        <div className="mb-5 rounded-2xl bg-danger-soft px-5 py-4 text-sm text-danger-text">
          <p className="font-semibold">{n.exception_reason ?? "The customer reported a problem"}</p>
          <p className="mt-1">
            Talk to {n.customer_name}
            {canEdit && (
              <>
                {" "}
                (
                <Link href={`/customers/${n.customer_id}`} className="font-semibold underline">
                  contact details
                </Link>
                )
              </>
            )}
            . If less was delivered than it says below, correct the quantities first, then say how it was settled.
          </p>
          {canEdit && (
            <div className="mt-3 flex flex-col gap-2 sm:flex-row">
              <label htmlFor="outcome" className="sr-only">
                How it was settled
              </label>
              <Input id="outcome" value={outcome} onChange={(e) => setOutcome(e.target.value)} placeholder="e.g. Replaced the damaged bag" className="sm:flex-1" />
              <Button variant="outline" onClick={() => setRecording(true)}>
                Correct quantities
              </Button>
              <Button onClick={() => resolve.mutate()} disabled={outcome.trim().length < 3 || resolve.isPending}>
                Sorted out
              </Button>
            </div>
          )}
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-[1fr_360px]">
        <div className="flex flex-col gap-5">
          <Card>
            <CardHeader title="Goods" />
            <CardBody>
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border text-left text-foreground-secondary">
                    <th scope="col" className="py-2 pr-3 font-medium">Item</th>
                    <th scope="col" className="py-2 pr-3 text-right font-medium">Sent</th>
                    <th scope="col" className="py-2 text-right font-medium">Received</th>
                  </tr>
                </thead>
                <tbody>
                  {n.lines.map((l) => {
                    const short = l.qty_delivered !== null && Number(l.qty_delivered) < Number(l.qty_ordered);
                    return (
                      <tr key={l.id} className="border-b border-border/60">
                        <th scope="row" className="py-2.5 pr-3 text-left font-normal whitespace-pre-line">
                          {l.description}
                          {Number(l.qty_credited) > 0 && <span className="block text-xs text-muted">{qtyText(l.qty_credited)} credited</span>}
                        </th>
                        <td className="money py-2.5 pr-3 text-right">{qtyText(l.qty_ordered)}</td>
                        <td className={short ? "money py-2.5 text-right font-semibold text-warning-text" : "money py-2.5 text-right"}>
                          {l.qty_delivered === null ? "–" : qtyText(l.qty_delivered)}
                          {short && <span className="sr-only"> (short)</span>}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </CardBody>
          </Card>

          {n.files.length > 0 && (
            <Card>
              <CardHeader title="Proof of delivery" description="Private to your business." />
              <CardBody className="grid gap-4 sm:grid-cols-2">
                {n.files.map((f) => (
                  <figure key={f.id}>
                    <DeliveryImage noteId={n.id} fileId={f.id} alt={f.kind === "signature" ? `Signature of ${n.signed_by_name ?? "the customer"}` : `Photo for ${n.number}`} />
                    <figcaption className="mt-1.5 text-xs text-muted">
                      {f.kind === "signature" ? "Signature" : f.source === "whatsapp" ? "Photo from WhatsApp" : "Photo"} · {formatWhen(f.created_at)}
                    </figcaption>
                  </figure>
                ))}
              </CardBody>
            </Card>
          )}
        </div>

        <div className="flex flex-col gap-5">
          <Card>
            <CardBody>
              <dl className="flex flex-col gap-3 text-sm">
                <Row label="Customer">
                  <Link href={`/customers/${n.customer_id}`} className="font-medium text-primary-strong hover:underline">{n.customer_name}</Link>
                </Row>
                <Row label="Invoice">
                  <Link href={`/invoices/${n.invoice_id}`} className="money font-medium text-primary-strong hover:underline">{n.invoice_number}</Link>
                </Row>
                <Row label="Date">{formatDate(n.issue_date)}</Row>
                {n.deliver_to && <Row label="Deliver to"><span className="whitespace-pre-line">{n.deliver_to}</span></Row>}
                {n.instructions && <Row label="Instructions">{n.instructions}</Row>}
                {n.delivered_at && <Row label="Delivered">{formatWhen(n.delivered_at)}</Row>}
                {n.captured_by && <Row label="How">{HOW[n.captured_by] ?? n.captured_by}</Row>}
                {n.signed_by_name && <Row label="Signed by">{n.signed_by_name}</Row>}
                {n.status === "partially_delivered" && n.exception_reason && <Row label="Why short">{n.exception_reason}</Row>}
                {n.customer_confirmed_at && <Row label="Customer confirmed">{formatWhen(n.customer_confirmed_at)}</Row>}
                {n.gps_lat && n.gps_lng && (
                  <Row label="Location">
                    <a href={`https://www.google.com/maps?q=${n.gps_lat},${n.gps_lng}`} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 font-medium text-primary-strong hover:underline">
                      <MapPin className="size-4" aria-hidden /> Open map
                    </a>
                  </Row>
                )}
              </dl>
            </CardBody>
          </Card>

          {canEdit && waiting && (
            <Card>
              <CardHeader title="Getting it signed" />
              <CardBody className="flex flex-col gap-3 text-sm text-foreground-secondary">
                <p>Send the driver the link, or print the note: the square code on it opens the same page.</p>
                {wa.data?.enabled && wa.data.display_number && (
                  <p>
                    Signed on paper? The driver can WhatsApp a photo of the page to <strong className="money">{wa.data.display_number}</strong> and it files itself here.
                  </p>
                )}
                <Button variant="outline" onClick={() => void navigator.clipboard.writeText(n.delivery_url).then(() => toast("Link copied"))}>
                  <Copy aria-hidden /> Copy the link
                </Button>
                {n.status === "issued" && (
                  <Button variant="outline" onClick={() => dispatch.mutate()} disabled={dispatch.isPending}>
                    <Truck aria-hidden /> Mark as on the way
                  </Button>
                )}
                {wa.data?.can_send && (
                  <Button variant="outline" onClick={() => send.mutate()} disabled={send.isPending}>
                    {send.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <MessageCircle aria-hidden />} Tell the customer it&apos;s coming
                  </Button>
                )}
                <button type="button" onClick={() => setCancelling(true)} className="self-start rounded-md font-medium text-danger-text hover:underline">
                  Cancel this delivery note
                </button>
              </CardBody>
            </Card>
          )}
        </div>
      </div>

      <RecordPanel key={`${n.id}-${n.status}-${recording}`} note={n} open={recording} onOpenChange={setRecording} onSaved={saved(n.needs_check ? "Quantities confirmed" : "Delivery recorded")} />
      <ConfirmDialog
        open={cancelling}
        onOpenChange={setCancelling}
        title={`Cancel ${n.number}?`}
        description="The goods can go on a new delivery note. The number stays used, so your numbering has no gaps."
        confirmLabel="Cancel delivery note"
        pending={cancel.isPending}
        onConfirm={() => cancel.mutate()}
      />
    </>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-4">
      <dt className="shrink-0 text-muted">{label}</dt>
      <dd className="min-w-0 text-right">{children}</dd>
    </div>
  );
}

function RecordPanel({ note, open, onOpenChange, onSaved }: { note: Delivery; open: boolean; onOpenChange: (o: boolean) => void; onSaved: (n: Delivery) => void }) {
  const toast = useToast();
  const [qty, setQty] = useState<Record<string, string>>(() => Object.fromEntries(note.lines.map((l) => [l.id, qtyText(l.qty_delivered ?? l.qty_ordered)])));
  const [name, setName] = useState(note.signed_by_name ?? "");
  const [reason, setReason] = useState(note.status === "partially_delivered" ? (note.exception_reason ?? "") : "");
  const lines = note.lines.map((l) => ({ ...l, value: Number((qty[l.id] ?? "").replace(",", ".") || "NaN") }));
  const bad = lines.some((l) => !Number.isFinite(l.value) || l.value < 0 || l.value > Number(l.qty_ordered));
  const short = lines.some((l) => l.value < Number(l.qty_ordered));
  const save = useMutation({
    mutationFn: () =>
      api.deliveries.record(note.id, {
        lines: lines.map((l) => ({ id: l.id, qty: String(l.value) })),
        signed_by: name.trim().length >= 2 ? name.trim() : null,
        reason: short ? reason.trim() || null : null,
      }),
    onSuccess: onSaved,
    onError: (e) => toast(errText(e), "error"),
  });
  return (
    <SlideOver
      open={open}
      onOpenChange={onOpenChange}
      title={note.needs_check ? "Confirm quantities" : "Record delivery"}
      description="Enter what the customer actually received."
      footer={
        <Button className="w-full" onClick={() => save.mutate()} disabled={bad || save.isPending}>
          {save.isPending && <Loader2 className="animate-spin" aria-hidden />}
          Save
        </Button>
      }
    >
      <div className="flex flex-col gap-4">
        {lines.map((l) => (
          <div key={l.id} className="flex items-center gap-3">
            <label htmlFor={`r-${l.id}`} className="min-w-0 flex-1 text-sm">
              <span className="line-clamp-2">{l.description}</span>
              <span className="text-xs text-muted">{qtyText(l.qty_ordered)} sent</span>
            </label>
            <Input id={`r-${l.id}`} inputMode="decimal" className="money w-24 text-right" value={qty[l.id] ?? ""} onChange={(e) => setQty((s) => ({ ...s, [l.id]: e.target.value }))} />
          </div>
        ))}
        {bad && (
          <p role="alert" className="text-sm text-danger-text">
            Received can&apos;t be more than what was sent.
          </p>
        )}
        {short && !bad && (
          <Field label="Why is it short?" htmlFor="r-reason" optional>
            <Textarea id="r-reason" rows={2} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. 2 bags torn, sent back" />
          </Field>
        )}
        <Field label="Received by" htmlFor="r-name" optional>
          <Input id="r-name" value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
      </div>
    </SlideOver>
  );
}
