"use client";

import * as Dialog from "@radix-ui/react-dialog";
import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  Banknote,
  Ban,
  BellRing,
  CheckCircle2,
  Copy,
  Download,
  ExternalLink,
  FolderArchive,
  FileText,
  Link2,
  Loader2,
  MessageCircle,
  MoreHorizontal,
  Pencil,
  Receipt,
  ReceiptText,
  Send,
  Sparkles,
  Trash2,
  Undo2,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";
import { StatusBadge } from "@/components/documents/StatusBadge";
import { useWhatsAppSend } from "@/components/whatsapp/useWhatsApp";
import { OrderCard } from "@/components/deliveries/OrderCard";
import { WhatsAppHistory } from "@/components/whatsapp/WhatsAppHistory";
import { useSession } from "@/components/layout/AppShell";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Textarea } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { ApiError, api, openPdf, queryKeys, type DocKind } from "@/lib/api";
import { formatDate, formatZAR } from "@/lib/format";
import type { Invoice, Quote } from "@/lib/schemas";
import { DocumentPreviewFrame } from "./DocumentPreviewFrame";
import { LoadError, Loading } from "./DocumentPages";
import { CreditNotePanel } from "./CreditNotePanel";
import { OnlinePaymentsCard } from "./OnlinePaymentsCard";
import { RefundPanel, RefundsCard } from "./Refunds";
import { PAYMENT_METHODS, RecordPaymentPanel } from "./RecordPaymentPanel";
import { useSendReminder } from "./useSendReminder";

function errMsg(err: unknown) {
  return err instanceof ApiError ? err.userMessage : "Something went wrong. Please try again.";
}

function useDocActions(kind: DocKind) {
  const qc = useQueryClient();
  const toast = useToast();
  const router = useRouter();
  const refresh = (doc: Quote | Invoice) => {
    qc.setQueryData(kind === "quote" ? queryKeys.quote(doc.id) : queryKeys.invoice(doc.id), doc);
    void qc.invalidateQueries({ queryKey: [`${kind}s`] });
  };
  return { qc, toast, router, refresh };
}

function PdfButtons({ kind, id }: { kind: DocKind; id: string }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const go = async (mode: "download" | "view") => {
    setBusy(true);
    try {
      await openPdf(kind, id, mode);
    } catch (err) {
      toast(errMsg(err), "error");
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Button variant="outline" onClick={() => void go("download")} disabled={busy}>
        {busy ? <Loader2 className="animate-spin" aria-hidden /> : <Download aria-hidden />}
        PDF
      </Button>
      <Button variant="ghost" size="icon" onClick={() => void go("view")} aria-label="Open PDF in a new tab" title="Open PDF">
        <ExternalLink />
      </Button>
    </>
  );
}

function MoreMenu({ items }: { items: { label: string; icon: typeof Copy; onSelect: () => void; danger?: boolean }[] }) {
  if (!items.length) return null;
  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger asChild>
        <Button variant="ghost" size="icon" aria-label="More actions">
          <MoreHorizontal />
        </Button>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content align="end" sideOffset={6} className="z-50 min-w-48 rounded-[14px] border border-border bg-surface p-1.5 shadow-overlay">
          {items.map(({ label, icon: Icon, onSelect, danger }) => (
            <DropdownMenu.Item
              key={label}
              onSelect={onSelect}
              className={`flex h-10 cursor-pointer items-center gap-2.5 rounded-lg px-3 text-sm outline-none data-[highlighted]:bg-surface-muted ${danger ? "text-danger-text" : "text-foreground-secondary"}`}
            >
              <Icon className="size-4" aria-hidden />
              {label}
            </DropdownMenu.Item>
          ))}
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}

/**
 * Send the document on WhatsApp: through the Business API when it's connected (PDF + "View"
 * link, delivery receipts), otherwise by opening WhatsApp with the message typed out.
 * A draft is numbered (marked as sent) first.
 */
function WhatsAppButton({ kind, doc, primary }: { kind: DocKind; doc: Quote | Invoice; primary?: boolean }) {
  const { business } = useSession();
  const { refresh } = useDocActions(kind);
  const wa = useWhatsAppSend();
  const c = doc.customer;
  const first = (c.contact_person ?? c.name).split(" ")[0];
  const what = doc.number ? `${kind} ${doc.number}` : `your ${kind}`;
  const send = () =>
    wa.send(
      { kind, id: doc.id },
      {
        phone: c.whatsapp_opt_in ? c.phone_whatsapp : null,
        message: (link) =>
          `Hi ${first}, here is ${what} from ${business.trading_name ?? business.name} for ${formatZAR(doc.total)}.` +
          (link ? `

View it here: ${link}` : ""),
        share: { kind, id: doc.id },
        prepare:
          doc.status === "draft"
            ? async () => refresh(kind === "invoice" ? await api.invoices.send(doc.id) : await api.quotes.send(doc.id))
            : undefined,
      },
    );
  return (
    <Button variant={primary ? "primary" : "outline"} onClick={send} disabled={wa.pending}>
      {wa.pending ? <Loader2 className="animate-spin" aria-hidden /> : <MessageCircle aria-hidden />}
      Send on WhatsApp
    </Button>
  );
}

function Shell({
  kind,
  doc,
  title,
  status,
  actions,
  side,
}: {
  kind: DocKind;
  doc: Quote | Invoice;
  title: string;
  status: ReactNode;
  actions: ReactNode;
  side: ReactNode;
}) {
  const html = useQuery({
    queryKey: queryKeys.documentHtml(kind, doc.id, doc.updated_at),
    queryFn: () => (kind === "quote" ? api.quotes.html(doc.id) : api.invoices.html(doc.id)),
    staleTime: Infinity,
  });
  return (
    <>
      <Link
        href={`/${kind}s`}
        className="mb-3 inline-flex items-center gap-1.5 rounded-md text-sm font-medium text-foreground-secondary hover:text-foreground"
      >
        <ArrowLeft className="size-4" aria-hidden /> {kind === "quote" ? "Quotes" : "Invoices"}
      </Link>
      <div className="mb-5 flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-[22px] font-semibold tracking-tight sm:text-2xl">{title}</h1>
            {status}
          </div>
          <p className="mt-1 text-sm text-foreground-secondary">
            <Link href={`/customers/${doc.customer.id}`} className="font-medium text-foreground hover:underline">
              {doc.customer.name}
            </Link>
            {" · "}
            <span className="money">{formatZAR(doc.total)}</span>
          </p>
        </div>
        <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto">{actions}</div>
      </div>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 xl:grid-cols-[minmax(0,1fr)_340px] xl:items-start">
        <DocumentPreviewFrame html={html.data} loading={html.isFetching} title={title} className="order-2 xl:order-1" />
        <div className="order-1 flex flex-col gap-4 xl:order-2">{side}</div>
      </div>
    </>
  );
}

function Row({ label, children, strong }: { label: string; children: ReactNode; strong?: boolean }) {
  return (
    <div className={`flex items-baseline justify-between gap-3 ${strong ? "border-t border-border pt-2 text-base font-semibold" : ""}`}>
      <dt className={strong ? "" : "text-muted"}>{label}</dt>
      <dd className="money text-right">{children}</dd>
    </div>
  );
}

function Activity({ events }: { events: [string, string | null][] }) {
  const shown = events.filter((e): e is [string, string] => !!e[1]);
  return (
    <Card>
      <CardHeader title="Activity" />
      <CardBody>
        <ol className="flex flex-col gap-2.5 text-sm">
          {shown.map(([label, at]) => (
            <li key={label} className="flex justify-between gap-3">
              <span className="text-foreground-secondary">{label}</span>
              <span className="text-muted">{formatDate(at)}</span>
            </li>
          ))}
        </ol>
      </CardBody>
    </Card>
  );
}

// --- Invoice --------------------------------------------------------------------------

export function InvoiceDetail() {
  const { id } = useParams<{ id: string }>();
  const { business } = useSession();
  const isAdmin = business.role === "owner" || business.role === "admin";
  const { toast, router, refresh, qc } = useDocActions("invoice");
  const [payOpen, setPayOpen] = useState(false);
  const [voidOpen, setVoidOpen] = useState(false);
  const [creditOpen, setCreditOpen] = useState(false);
  const [refundOpen, setRefundOpen] = useState(false);
  const remind = useSendReminder();
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [removePayment, setRemovePayment] = useState<string | null>(null);

  const query = useQuery({ queryKey: queryKeys.invoice(id), queryFn: () => api.invoices.get(id) });
  const paySettings = useQuery({ queryKey: queryKeys.paymentSettings, queryFn: api.payments.settings });
  const takesOnline = (paySettings.data?.accounts.length ?? 0) > 0;

  const copyPayLink = async () => {
    try {
      const { url } = await api.whatsapp.shareLink("invoice", id);
      await navigator.clipboard.writeText(url);
      toast("Payment link copied: the customer can view the invoice and pay online");
    } catch (e) {
      toast(errMsg(e), "error");
    }
  };

  const send = useMutation({
    mutationFn: () => api.invoices.send(id),
    onSuccess: (inv) => {
      refresh(inv);
      toast(`${inv.number} marked as sent`);
    },
    onError: (e) => toast(errMsg(e), "error"),
  });
  const duplicate = useMutation({
    mutationFn: () => api.invoices.duplicate(id),
    onSuccess: (inv) => {
      void qc.invalidateQueries({ queryKey: queryKeys.invoices });
      toast("Copied to a new draft");
      router.push(`/invoices/${inv.id}/edit`);
    },
    onError: (e) => toast(errMsg(e), "error"),
  });
  const remove = useMutation({
    mutationFn: () => api.invoices.remove(id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.invoices });
      void qc.invalidateQueries({ queryKey: queryKeys.quotes });
      toast("Draft deleted");
      router.replace("/invoices");
    },
    onError: (e) => {
      setDeleteOpen(false);
      toast(errMsg(e), "error");
    },
  });
  const delPayment = useMutation({
    mutationFn: (pid: string) => api.invoices.deletePayment(id, pid),
    onSuccess: (inv) => {
      refresh(inv);
      setRemovePayment(null);
      toast("Payment removed");
    },
    onError: (e) => {
      setRemovePayment(null);
      toast(errMsg(e), "error");
    },
  });

  if (query.isLoading) return <Loading label="Loading invoice…" />;
  if (query.error || !query.data) return <LoadError error={query.error} back="/invoices" noun="Invoice" />;
  const inv: Invoice = query.data;
  const open = ["sent", "partially_paid", "overdue"].includes(inv.status);

  const actions =
    inv.status === "draft" ? (
      <>
        <Button asChild variant="outline">
          <Link href={`/invoices/${inv.id}/edit`}>
            <Pencil aria-hidden /> Edit
          </Link>
        </Button>
        <WhatsAppButton kind="invoice" doc={inv} primary />
        <Button variant="outline" onClick={() => send.mutate()} disabled={send.isPending}>
          {send.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <Send aria-hidden />}
          Mark as sent
        </Button>
        <PdfButtons kind="invoice" id={inv.id} />
        <MoreMenu
          items={[
            { label: "Duplicate", icon: Copy, onSelect: () => duplicate.mutate() },
            { label: "Delete draft", icon: Trash2, onSelect: () => setDeleteOpen(true), danger: true },
          ]}
        />
      </>
    ) : (
      <>
        {open && (
          <Button onClick={() => setPayOpen(true)}>
            <Banknote aria-hidden /> Record payment
          </Button>
        )}
        {open && (
          <Button variant="outline" onClick={() => remind.mutate(inv.id)} disabled={remind.isPending}>
            {remind.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <BellRing aria-hidden />}
            Send reminder
          </Button>
        )}
        {inv.status !== "void" && <WhatsAppButton kind="invoice" doc={inv} />}
        <PdfButtons kind="invoice" id={inv.id} />
        <MoreMenu
          items={[
            ...(open && takesOnline ? [{ label: "Copy payment link", icon: Link2, onSelect: () => void copyPayLink() }] : []),
            { label: "Duplicate", icon: Copy, onSelect: () => duplicate.mutate() },
            ...(open
              ? [{
                  label: "Write reminder with AI",
                  icon: Sparkles,
                  onSelect: () =>
                    router.push(`/ai-writer/new?kind=payment_reminder&customer=${inv.customer.id}&invoice=${inv.id}`),
                }]
              : []),
            ...(isAdmin && open
              ? [{ label: "Issue credit note", icon: ReceiptText, onSelect: () => setCreditOpen(true) }]
              : []),
            ...(isAdmin && inv.payments.length > 0
              ? [{ label: "Refund or reversed payment", icon: Undo2, onSelect: () => setRefundOpen(true) }]
              : []),
            ...(isAdmin
              ? [{
                  label: "Evidence pack (ZIP)",
                  icon: FolderArchive,
                  onSelect: () => void api.refunds.evidence(inv.id).catch((e) => toast(errMsg(e), "error")),
                }]
              : []),
            ...(isAdmin && open && inv.payments.length === 0 && inv.credit_notes.length === 0
              ? [{ label: "Void invoice", icon: Ban, onSelect: () => setVoidOpen(true), danger: true }]
              : []),
          ]}
        />
      </>
    );

  const side = (
    <>
      <Card>
        <CardBody>
          <dl className="flex flex-col gap-2 text-sm">
            <Row label="Invoice date">{formatDate(inv.issue_date)}</Row>
            <Row label="Due date">
              {formatDate(inv.due_date)}
              {inv.days_overdue > 0 && (
                <span className="block text-xs font-medium text-danger-text">{inv.days_overdue} days overdue</span>
              )}
            </Row>
            <Row label="Total">{formatZAR(inv.total)}</Row>
            {Number(inv.amount_paid) > 0 && <Row label="Paid">{formatZAR(inv.amount_paid)}</Row>}
            {Number(inv.amount_credited) > 0 && <Row label="Credited">{formatZAR(inv.amount_credited)}</Row>}
            {inv.status !== "void" && (
              <Row label="Balance due" strong>
                {formatZAR(inv.balance)}
              </Row>
            )}
          </dl>
          {inv.status === "draft" && (
            <p className="mt-4 rounded-xl bg-warning-soft px-3 py-2.5 text-[13px] text-warning-text">
              Draft: no number yet. Sending it on WhatsApp (or marking it as sent) numbers and locks it.
            </p>
          )}
          {inv.status === "void" && (
            <p className="mt-4 rounded-xl bg-surface-muted px-3 py-2.5 text-[13px] text-foreground-secondary">
              Voided{inv.void_reason ? `: ${inv.void_reason}` : ""}
            </p>
          )}
        </CardBody>
      </Card>

      {inv.status !== "draft" && (
        <Card>
          <CardHeader
            title="Payments"
            action={
              open ? (
                <Button variant="ghost" size="sm" onClick={() => setPayOpen(true)}>
                  Add
                </Button>
              ) : undefined
            }
          />
          <CardBody>
            {inv.payments.length === 0 ? (
              <p className="text-sm text-muted">No payments yet.</p>
            ) : (
              <ul className="flex flex-col divide-y divide-border text-sm">
                {inv.payments.map((p) => (
                  <li key={p.id} className="flex items-center gap-3 py-2.5 first:pt-0 last:pb-0">
                    <span className="min-w-0 flex-1">
                      <span className="money block font-semibold">{formatZAR(p.amount)}</span>
                      <span className="block truncate text-xs text-muted">
                        {formatDate(p.paid_at)} ·{" "}
                        {p.provider ? `Paid online (${p.provider === "payfast" ? "PayFast" : "Yoco"})` : PAYMENT_METHODS.find((m) => m.value === p.method)?.label}
                        {/* Online: the reference is "<Provider> <id>"; the provider is already named. */}
                        {p.reference ? ` · ${p.provider ? p.reference.split(" ").slice(1).join(" ") : p.reference}` : ""}
                      </span>
                    </span>
                    {isAdmin && (
                      <Button
                        variant="ghost"
                        size="icon"
                        onClick={() => setRemovePayment(p.id)}
                        aria-label={`Remove payment of ${formatZAR(p.amount)}`}
                        className="text-muted hover:bg-danger-soft hover:text-danger-text"
                      >
                        <Trash2 />
                      </Button>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </CardBody>
        </Card>
      )}

      <RefundsCard invoice={inv} canEdit={isAdmin} />

      {inv.status !== "draft" && <OrderCard invoice={inv} />}

      {inv.status !== "draft" && <OnlinePaymentsCard invoiceId={inv.id} canResolve={isAdmin} />}

      {inv.credit_notes.length > 0 && (
        <Card>
          <CardHeader title="Credit notes" />
          <CardBody>
            <ul className="flex flex-col divide-y divide-border text-sm">
              {inv.credit_notes.map((c) => (
                <li key={c.id}>
                  <Link href={`/credit-notes/${c.id}`} className="flex items-center gap-3 py-2.5 hover:underline">
                    <span className="min-w-0 flex-1">
                      <span className="money block font-medium">{c.number}</span>
                      <span className="block truncate text-xs text-muted">
                        {formatDate(c.issue_date)} · {c.reason}
                      </span>
                    </span>
                    <span className="money font-semibold">-{formatZAR(c.total)}</span>
                  </Link>
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
      )}

      {inv.source_quote_id && (
        <Link href={`/quotes/${inv.source_quote_id}`} className="card flex items-center gap-3 p-4 text-sm hover:bg-surface-muted">
          <FileText className="size-4 text-muted" aria-hidden />
          Created from a quote
        </Link>
      )}

      {inv.status !== "draft" && <WhatsAppHistory docType="invoice" docId={inv.id} customerId={inv.customer.id} />}

      <Activity
        events={[
          ["Created", inv.created_at],
          ["Marked as sent", inv.sent_at],
          ...inv.payments.map((p): [string, string] => [`Paid ${formatZAR(p.amount)}`, p.paid_at]),
          ...inv.credit_notes.map((c): [string, string] => [`${c.number}: -${formatZAR(c.total)}`, c.issue_date]),
          ["Voided", inv.voided_at],
        ]}
      />
    </>
  );

  return (
    <>
      <Shell
        kind="invoice"
        doc={inv}
        title={inv.number ?? "Draft invoice"}
        status={<StatusBadge status={inv.status} />}
        actions={actions}
        side={side}
      />
      <RecordPaymentPanel invoice={inv} open={payOpen} onOpenChange={setPayOpen} />
      <RefundPanel invoice={inv} open={refundOpen} onOpenChange={setRefundOpen} />
      <CreditNotePanel invoice={inv} open={creditOpen} onOpenChange={setCreditOpen} />
      <VoidDialog invoice={inv} open={voidOpen} onOpenChange={setVoidOpen} onDone={refresh} />
      <ConfirmDialog
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        title="Delete this draft?"
        description="The draft is removed. It never had a number, so your numbering stays unbroken."
        confirmLabel="Delete draft"
        onConfirm={() => remove.mutate()}
        pending={remove.isPending}
      />
      <ConfirmDialog
        open={removePayment !== null}
        onOpenChange={(o) => !o && setRemovePayment(null)}
        title="Remove this payment?"
        description="The invoice balance goes back up by this amount. Use this to fix a payment recorded by mistake."
        confirmLabel="Remove payment"
        onConfirm={() => removePayment && delPayment.mutate(removePayment)}
        pending={delPayment.isPending}
      />
    </>
  );
}

function VoidDialog({
  invoice,
  open,
  onOpenChange,
  onDone,
}: {
  invoice: Invoice;
  open: boolean;
  onOpenChange: (o: boolean) => void;
  onDone: (inv: Invoice) => void;
}) {
  const toast = useToast();
  const [reason, setReason] = useState("");
  const voidIt = useMutation({
    mutationFn: () => api.invoices.void(invoice.id, reason.trim()),
    onSuccess: (inv) => {
      onDone(inv);
      onOpenChange(false);
      toast(`${inv.number} voided`);
    },
    onError: (e) => toast(errMsg(e), "error"),
  });
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-[55] bg-slate-900/40 backdrop-blur-[2px]" />
        <Dialog.Content className="fixed inset-x-4 top-1/2 z-[56] mx-auto max-w-md -translate-y-1/2 rounded-[16px] border border-border bg-surface p-6 shadow-overlay outline-none">
          <Dialog.Title className="text-lg font-semibold">Void {invoice.number}?</Dialog.Title>
          <Dialog.Description className="mt-2 text-sm text-foreground-secondary">
            The invoice stays on record (and keeps its number) but no longer counts as owed. This can&apos;t be undone.
          </Dialog.Description>
          <label htmlFor="void-reason" className="mt-4 mb-1.5 block text-sm font-medium">
            Reason
          </label>
          <Textarea id="void-reason" rows={2} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Issued to the wrong customer" />
          <div className="mt-6 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
            <Dialog.Close asChild>
              <Button variant="outline">Cancel</Button>
            </Dialog.Close>
            <Button variant="danger" disabled={reason.trim().length < 3 || voidIt.isPending} onClick={() => voidIt.mutate()}>
              {voidIt.isPending && <Loader2 className="animate-spin" aria-hidden />}
              Void invoice
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

// --- Quote ----------------------------------------------------------------------------

export function QuoteDetail() {
  const { id } = useParams<{ id: string }>();
  const { toast, router, refresh, qc } = useDocActions("quote");
  const [deleteOpen, setDeleteOpen] = useState(false);

  const query = useQuery({ queryKey: queryKeys.quote(id), queryFn: () => api.quotes.get(id) });

  const act = useMutation({
    mutationFn: (action: "send" | "accept" | "decline") => api.quotes[action](id),
    onSuccess: (q, action) => {
      refresh(q);
      toast(
        action === "send" ? `${q.number} marked as sent` : action === "accept" ? "Marked as accepted" : "Marked as declined",
      );
    },
    onError: (e) => toast(errMsg(e), "error"),
  });
  const convert = useMutation({
    mutationFn: () => api.quotes.convert(id),
    onSuccess: (inv) => {
      void qc.invalidateQueries({ queryKey: queryKeys.quotes });
      void qc.invalidateQueries({ queryKey: queryKeys.invoices });
      toast("Invoice drafted from the quote. Check it, then mark it as sent.");
      router.push(`/invoices/${inv.id}/edit`);
    },
    onError: (e) => toast(errMsg(e), "error"),
  });
  const duplicate = useMutation({
    mutationFn: () => api.quotes.duplicate(id),
    onSuccess: (q) => {
      void qc.invalidateQueries({ queryKey: queryKeys.quotes });
      toast("Copied to a new draft");
      router.push(`/quotes/${q.id}/edit`);
    },
    onError: (e) => toast(errMsg(e), "error"),
  });
  const remove = useMutation({
    mutationFn: () => api.quotes.remove(id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.quotes });
      toast("Draft deleted");
      router.replace("/quotes");
    },
    onError: (e) => {
      setDeleteOpen(false);
      toast(errMsg(e), "error");
    },
  });

  if (query.isLoading) return <Loading label="Loading quote…" />;
  if (query.error || !query.data) return <LoadError error={query.error} back="/quotes" noun="Quote" />;
  const q: Quote = query.data;
  const busy = act.isPending || convert.isPending;
  // Expired quotes need "Accepted" first, so nobody invoices stale prices by accident.
  const canConvert = q.status === "sent" || q.status === "accepted";
  const aiLink = (kind: string) => `/ai-writer/new?kind=${kind}&customer=${q.customer.id}&quote=${q.id}`;

  const actions =
    q.status === "draft" ? (
      <>
        <Button asChild variant="outline">
          <Link href={`/quotes/${q.id}/edit`}>
            <Pencil aria-hidden /> Edit
          </Link>
        </Button>
        <WhatsAppButton kind="quote" doc={q} primary />
        <Button variant="outline" onClick={() => act.mutate("send")} disabled={busy}>
          {act.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <Send aria-hidden />}
          Mark as sent
        </Button>
        <PdfButtons kind="quote" id={q.id} />
        <MoreMenu
          items={[
            { label: "Write proposal with AI", icon: Sparkles, onSelect: () => router.push(aiLink("proposal")) },
            { label: "Duplicate", icon: Copy, onSelect: () => duplicate.mutate() },
            { label: "Delete draft", icon: Trash2, onSelect: () => setDeleteOpen(true), danger: true },
          ]}
        />
      </>
    ) : (
      <>
        {canConvert && (
          <Button onClick={() => convert.mutate()} disabled={busy}>
            {convert.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <Receipt aria-hidden />}
            Convert to invoice
          </Button>
        )}
        {q.status === "converted" && q.converted_invoice_id && (
          <Button asChild>
            <Link href={`/invoices/${q.converted_invoice_id}`}>
              <Receipt aria-hidden /> View invoice
            </Link>
          </Button>
        )}
        {["sent", "expired", "declined"].includes(q.status) && (
          <Button variant="outline" onClick={() => act.mutate("accept")} disabled={busy}>
            <CheckCircle2 aria-hidden /> Mark accepted
          </Button>
        )}
        {["sent", "expired"].includes(q.status) && <WhatsAppButton kind="quote" doc={q} />}
        <PdfButtons kind="quote" id={q.id} />
        <MoreMenu
          items={[
            ...(["sent", "expired", "accepted"].includes(q.status)
              ? [{ label: "Mark declined", icon: XCircle, onSelect: () => act.mutate("decline") }]
              : []),
            ...(["sent", "expired"].includes(q.status)
              ? [{ label: "Write follow-up with AI", icon: Sparkles, onSelect: () => router.push(aiLink("follow_up")) }]
              : []),
            { label: "Write proposal with AI", icon: Sparkles, onSelect: () => router.push(aiLink("proposal")) },
            { label: "Duplicate", icon: Copy, onSelect: () => duplicate.mutate() },
          ]}
        />
      </>
    );

  const side = (
    <>
      <Card>
        <CardBody>
          <dl className="flex flex-col gap-2 text-sm">
            <Row label="Quote date">{formatDate(q.issue_date)}</Row>
            <Row label="Valid until">
              {formatDate(q.valid_until)}
              {q.status === "expired" && <span className="block text-xs font-medium text-warning-text">Expired</span>}
            </Row>
            <Row label="Total" strong>
              {formatZAR(q.total)}
            </Row>
          </dl>
          {q.status === "expired" && (
            <p className="mt-4 rounded-xl bg-warning-soft px-3 py-2.5 text-[13px] text-warning-text">
              This quote has expired. If the customer still wants it, mark it accepted, or duplicate it with today&apos;s
              prices.
            </p>
          )}
          {q.status === "draft" && (
            <p className="mt-4 rounded-xl bg-warning-soft px-3 py-2.5 text-[13px] text-warning-text">
              Draft: no number yet. Sending it on WhatsApp (or marking it as sent) numbers and locks it.
            </p>
          )}
        </CardBody>
      </Card>
      {q.status !== "draft" && <WhatsAppHistory docType="quote" docId={q.id} customerId={q.customer.id} />}
      <Activity
        events={[
          ["Created", q.created_at],
          ["Marked as sent", q.sent_at],
          ["Accepted", q.accepted_at],
          ["Declined", q.declined_at],
        ]}
      />
    </>
  );

  return (
    <>
      <Shell
        kind="quote"
        doc={q}
        title={q.number ?? "Draft quote"}
        status={<StatusBadge status={q.status} />}
        actions={actions}
        side={side}
      />
      <ConfirmDialog
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        title="Delete this draft?"
        description="The draft quote is removed."
        confirmLabel="Delete draft"
        onConfirm={() => remove.mutate()}
        pending={remove.isPending}
      />
    </>
  );
}
