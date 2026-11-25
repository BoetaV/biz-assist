"use client";

import * as Dialog from "@radix-ui/react-dialog";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  Banknote,
  FileText,
  Image as ImageIcon,
  Loader2,
  Lock,
  MessageCircle,
  Paperclip,
  Plus,
  Receipt,
  ScrollText,
  SendHorizontal,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Fragment, useEffect, useRef, useState } from "react";
import { CustomerPicker } from "@/components/documents/CustomerPicker";
import { RecordPaymentPanel } from "@/components/documents/RecordPaymentPanel";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/input";
import { SearchInput } from "@/components/ui/SearchInput";
import { useToast } from "@/components/ui/toast";
import { ApiError, api, queryKeys } from "@/lib/api";
import { formatDate, formatPhone, formatTime, formatWhen, formatZAR } from "@/lib/format";
import { useDebounced } from "@/lib/hooks";
import type { Invoice, WaConversation, WaMessage, WaThread } from "@/lib/schemas";
import { cn } from "@/lib/utils";
import { MessageStatus } from "./MessageStatus";
import { useWhatsAppSend, waitUntilSent } from "./useWhatsApp";

function initials(name: string) {
  return name
    .split(/\s+/)
    .slice(0, 2)
    .map((w) => w[0]?.toUpperCase() ?? "")
    .join("");
}

const DOC_HREF: Record<string, string> = { invoice: "/invoices", reminder: "/invoices", receipt: "/invoices", quote: "/quotes" };

// --- list -------------------------------------------------------------------------------

function ConversationList({
  selected,
  onSelect,
  onNew,
}: {
  selected: string | null;
  onSelect: (id: string) => void;
  onNew: () => void;
}) {
  const [q, setQ] = useState("");
  const term = useDebounced(q, 250);
  const list = useQuery({
    queryKey: queryKeys.waConversations(term),
    queryFn: () => api.whatsapp.conversations(term),
    refetchInterval: 10_000,
  });

  return (
    <div className="flex min-h-0 flex-col">
      <div className="flex items-center gap-2 border-b border-border p-3">
        <SearchInput value={q} onChange={setQ} placeholder="Search chats" label="Search conversations" className="flex-1" />
        <Button size="icon" variant="secondary" onClick={onNew} aria-label="New message" title="New message">
          <Plus />
        </Button>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {list.isLoading ? (
          <div className="flex flex-col gap-2 p-3">
            {[0, 1, 2].map((i) => (
              <div key={i} className="h-16 animate-pulse rounded-xl bg-surface-muted" />
            ))}
          </div>
        ) : !list.data?.length ? (
          <p className="p-6 text-center text-sm text-muted">
            {term ? "No chats match that search." : "No conversations yet. Send an invoice or quote on WhatsApp to start one."}
          </p>
        ) : (
          <ul className="p-1.5">
            {list.data.map((c) => (
              <ConversationRow key={c.customer_id} c={c} active={c.customer_id === selected} onSelect={onSelect} />
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

function ConversationRow({ c, active, onSelect }: { c: WaConversation; active: boolean; onSelect: (id: string) => void }) {
  const preview = (c.last.direction === "outbound" ? "You: " : "") + (c.last.doc_label && c.last.direction === "outbound" ? `${c.last.doc_label} · ` : "") + c.last.body;
  return (
    <li>
      <button
        type="button"
        onClick={() => onSelect(c.customer_id)}
        aria-current={active ? "true" : undefined}
        className={cn(
          "flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left hover:bg-surface-muted",
          active && "bg-primary-soft hover:bg-primary-soft",
        )}
      >
        <span className="grid size-10 shrink-0 place-items-center rounded-full bg-primary-soft text-sm font-semibold text-primary-strong">
          {initials(c.name)}
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex items-baseline justify-between gap-2">
            <span className={cn("truncate text-sm", c.unread ? "font-semibold" : "font-medium")}>{c.name}</span>
            <span className="shrink-0 text-[11px] text-muted">{formatWhen(c.last.created_at)}</span>
          </span>
          <span className="flex items-center justify-between gap-2">
            <span className={cn("truncate text-[13px]", c.unread ? "text-foreground" : "text-muted")}>{preview}</span>
            {c.unread > 0 && (
              <span className="grid min-w-5 shrink-0 place-items-center rounded-full bg-primary-strong px-1.5 text-[11px] font-semibold text-white">
                {c.unread}
                <span className="sr-only"> unread</span>
              </span>
            )}
          </span>
        </span>
      </button>
    </li>
  );
}

// --- thread -----------------------------------------------------------------------------

function MediaButton({ m }: { m: WaMessage }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const open = async () => {
    const tab = window.open("", "_blank");
    setBusy(true);
    try {
      const blob = await api.whatsapp.media(m.id);
      const url = URL.createObjectURL(blob);
      if (tab) tab.location.href = url;
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (err) {
      tab?.close();
      toast(err instanceof ApiError ? err.userMessage : "Couldn't open the attachment", "error");
    } finally {
      setBusy(false);
    }
  };
  const Icon = m.media_type === "image" ? ImageIcon : Paperclip;
  return (
    <button
      type="button"
      onClick={() => void open()}
      className="mt-1.5 inline-flex items-center gap-1.5 rounded-lg bg-surface px-2.5 py-1.5 text-[13px] font-medium text-primary-strong ring-1 ring-border hover:bg-surface-muted"
    >
      {busy ? <Loader2 className="size-4 animate-spin" aria-hidden /> : <Icon className="size-4" aria-hidden />}
      {m.media_type === "image" ? "View photo" : `Open ${m.media_filename ?? "attachment"}`}
    </button>
  );
}

function Bubble({ m }: { m: WaMessage }) {
  const out = m.direction === "outbound";
  const href = m.doc_type && m.doc_id && DOC_HREF[m.doc_type] ? `${DOC_HREF[m.doc_type]}/${m.doc_id}` : null;
  return (
    <li className={cn("flex", out ? "justify-end" : "justify-start")}>
      <div
        className={cn(
          "max-w-[85%] rounded-2xl px-3.5 py-2 text-[14px] leading-relaxed shadow-xs sm:max-w-[70%]",
          out ? "rounded-br-md bg-primary-soft text-foreground" : "rounded-bl-md bg-surface ring-1 ring-border",
          m.status === "failed" && "ring-1 ring-danger/40",
        )}
      >
        {m.doc_label && (
          <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-primary-strong">
            <FileText className="size-3.5" aria-hidden />
            {href ? (
              <Link href={href} className="hover:underline">
                {m.doc_label}
              </Link>
            ) : (
              m.doc_label
            )}
            {m.template_name && <span className="font-normal text-muted">· template</span>}
          </div>
        )}
        <p className="break-words whitespace-pre-wrap">{m.body}</p>
        {m.media_type && <MediaButton m={m} />}
        <div className="mt-1 flex items-center justify-end gap-2 text-[11px] text-muted">
          <span>{formatTime(m.created_at)}</span>
          {out && <MessageStatus status={m.status} />}
        </div>
        {m.error && <p className="mt-1 text-xs text-danger-text">{m.error}</p>}
      </div>
    </li>
  );
}

function dayLabel(iso: string) {
  const d = formatDate(iso);
  return d === formatDate(new Date()) ? "Today" : d;
}

function Thread({ customerId, onBack }: { customerId: string; onBack: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const listRef = useRef<HTMLOListElement>(null);
  const [draft, setDraft] = useState("");
  const [invoicesOpen, setInvoicesOpen] = useState(false);
  const wa = useWhatsAppSend();

  const thread = useQuery({
    queryKey: queryKeys.waThread(customerId),
    queryFn: () => api.whatsapp.thread(customerId),
    refetchInterval: 5_000,
  });
  const t: WaThread | undefined = thread.data;
  const unseen = t?.messages.some((m) => m.direction === "inbound") ?? false;
  const lastId = t?.messages.at(-1)?.id;

  // Opening the chat marks the customer's messages as seen.
  useEffect(() => {
    if (!unseen) return;
    void api.whatsapp.seen(customerId).then(() => {
      void qc.invalidateQueries({ queryKey: queryKeys.waStatus });
      void qc.invalidateQueries({ queryKey: ["whatsapp", "conversations"] });
    });
  }, [customerId, lastId, unseen, qc]);

  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight });
  }, [lastId]);

  const reply = useMutation({
    mutationFn: async (body: string) => waitUntilSent(await api.whatsapp.reply(customerId, body)),
    onSuccess: (m) => {
      setDraft("");
      void qc.invalidateQueries({ queryKey: ["whatsapp"] });
      if (m.status === "failed") toast(`Not sent: ${m.error ?? "WhatsApp refused the message."}`, "error");
    },
    onError: (err) => toast(err instanceof ApiError ? err.userMessage : "Couldn't send", "error"),
  });

  if (thread.isLoading) return <div className="m-4 h-40 animate-pulse rounded-2xl bg-surface-muted" />;
  if (!t) return <p className="p-6 text-sm text-danger-text">Couldn&apos;t load this conversation.</p>;

  const windowOpen = !!t.window_open_until;
  const canSend = draft.trim().length > 0 && windowOpen && !reply.isPending;

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <header className="flex items-center gap-3 border-b border-border px-3 py-2.5 sm:px-4">
        <Button variant="ghost" size="icon" onClick={onBack} aria-label="Back to conversations" className="lg:hidden">
          <ArrowLeft />
        </Button>
        <span className="grid size-10 shrink-0 place-items-center rounded-full bg-primary-soft text-sm font-semibold text-primary-strong">
          {initials(t.name)}
        </span>
        <div className="min-w-0 flex-1">
          <Link href={`/customers/${t.customer_id}`} className="block truncate font-semibold hover:underline">
            {t.name}
          </Link>
          <p className="truncate text-xs text-muted">
            {t.phone ? formatPhone(t.phone) : "No WhatsApp number"}
            {!t.opt_in && " · hasn't agreed to WhatsApp messages"}
          </p>
        </div>
      </header>

      <ol ref={listRef} className="flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto bg-background px-3 py-4 sm:px-5" aria-live="polite">
        {t.messages.length === 0 && (
          <li className="m-auto max-w-xs text-center text-sm text-muted">
            No messages yet. Start with an invoice, quote or statement: WhatsApp only allows approved templates to open a
            conversation.
          </li>
        )}
        {t.messages.map((m, i) => {
          const prev = t.messages[i - 1];
          const newDay = !prev || formatDate(prev.created_at) !== formatDate(m.created_at);
          return (
            <Fragment key={m.id}>
              {newDay && (
                <li className="my-1 self-center rounded-full bg-surface px-3 py-0.5 text-[11px] font-medium text-muted ring-1 ring-border">
                  {dayLabel(m.created_at)}
                </li>
              )}
              <Bubble m={m} />
            </Fragment>
          );
        })}
      </ol>

      <div className="border-t border-border p-3">
        <div className="mb-2 flex flex-wrap gap-1.5">
          <Button size="sm" variant="outline" onClick={() => setInvoicesOpen(true)}>
            <Receipt aria-hidden /> Invoices
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={wa.pending}
            onClick={() =>
              wa.send(
                { kind: "statement", id: t.customer_id },
                { phone: t.phone, message: (link) => `Your statement${link ? `: ${link}` : ""}`, share: { kind: "statement", id: t.customer_id } },
              )
            }
          >
            {wa.pending ? <Loader2 className="animate-spin" aria-hidden /> : <ScrollText aria-hidden />} Send statement
          </Button>
        </div>
        {windowOpen ? (
          <form
            className="flex items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (canSend) reply.mutate(draft.trim());
            }}
          >
            <label htmlFor="wa-reply" className="sr-only">
              Message
            </label>
            <Textarea
              id="wa-reply"
              rows={1}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  if (canSend) reply.mutate(draft.trim());
                }
              }}
              placeholder="Type a reply"
              maxLength={4000}
              className="max-h-40 min-h-11 flex-1 resize-none"
            />
            <Button type="submit" size="icon" disabled={!canSend} aria-label="Send">
              {reply.isPending ? <Loader2 className="animate-spin" /> : <SendHorizontal />}
            </Button>
          </form>
        ) : (
          <p className="flex items-start gap-2 rounded-xl bg-surface-muted px-3 py-2.5 text-[13px] text-foreground-secondary">
            <Lock className="mt-0.5 size-4 shrink-0" aria-hidden />
            Free replies are open for 24 hours after the customer messages you. Until then, send an invoice, quote,
            statement or reminder (approved WhatsApp templates).
          </p>
        )}
        {windowOpen && t.window_open_until && (
          <p className="mt-1.5 text-[11px] text-muted">You can reply freely until {formatWhen(t.window_open_until)}.</p>
        )}
      </div>

      <InvoicesDialog customerId={t.customer_id} name={t.name} open={invoicesOpen} onOpenChange={setInvoicesOpen} />
    </div>
  );
}

/** Quick actions from a chat: send an invoice, or record the payment they just told you about. */
function InvoicesDialog({
  customerId,
  name,
  open,
  onOpenChange,
}: {
  customerId: string;
  name: string;
  open: boolean;
  onOpenChange: (o: boolean) => void;
}) {
  const params = { customer_id: customerId, limit: 20 };
  const invoices = useQuery({
    queryKey: queryKeys.invoiceList(params),
    queryFn: () => api.invoices.list(params),
    enabled: open,
  });
  const [paying, setPaying] = useState<Invoice | null>(null);
  const wa = useWhatsAppSend({ onDone: () => onOpenChange(false) });
  const toast = useToast();
  const items = (invoices.data?.items ?? []).filter((i) => i.status !== "void" && i.status !== "paid");

  const startPayment = async (id: string) => {
    try {
      setPaying(await api.invoices.get(id));
      onOpenChange(false);
    } catch (err) {
      toast(err instanceof ApiError ? err.userMessage : "Couldn't open the invoice", "error");
    }
  };

  return (
    <>
      <Dialog.Root open={open} onOpenChange={onOpenChange}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-[55] bg-slate-900/40 backdrop-blur-[2px]" />
          <Dialog.Content className="fixed inset-x-3 top-1/2 z-[56] mx-auto max-h-[80dvh] max-w-lg -translate-y-1/2 overflow-y-auto rounded-[16px] border border-border bg-surface p-5 shadow-overlay outline-none">
            <div className="mb-3 flex items-start justify-between gap-3">
              <div>
                <Dialog.Title className="text-lg font-semibold">Invoices for {name}</Dialog.Title>
                <Dialog.Description className="text-sm text-muted">Unpaid and draft invoices</Dialog.Description>
              </div>
              <Dialog.Close asChild>
                <Button variant="ghost" size="icon" aria-label="Close">
                  <X />
                </Button>
              </Dialog.Close>
            </div>
            {invoices.isLoading ? (
              <div className="h-24 animate-pulse rounded-xl bg-surface-muted" />
            ) : items.length === 0 ? (
              <p className="py-6 text-center text-sm text-muted">Nothing owed and no drafts.</p>
            ) : (
              <ul className="flex flex-col divide-y divide-border">
                {items.map((i) => (
                  <li key={i.id} className="flex flex-wrap items-center gap-2 py-3">
                    <span className="min-w-0 flex-1 text-sm">
                      <span className="money block font-medium">{i.number ?? "Draft invoice"}</span>
                      <span className="block text-xs text-muted">
                        {formatZAR(i.status === "draft" ? i.total : i.balance)} {i.status === "draft" ? "· draft" : "owed"}
                        {i.days_overdue > 0 ? ` · ${i.days_overdue} days late` : ""}
                      </span>
                    </span>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={wa.pending}
                      onClick={() =>
                        wa.send(
                          { kind: "invoice", id: i.id },
                          { phone: null, message: (link) => `Invoice ${i.number ?? ""}${link ? `: ${link}` : ""}`, share: { kind: "invoice", id: i.id } },
                        )
                      }
                    >
                      <MessageCircle aria-hidden /> Send
                    </Button>
                    {i.status !== "draft" && (
                      <Button size="sm" variant="ghost" onClick={() => void startPayment(i.id)}>
                        <Banknote aria-hidden /> Record payment
                      </Button>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
      {paying && <RecordPaymentPanel invoice={paying} open={!!paying} onOpenChange={(o) => !o && setPaying(null)} />}
    </>
  );
}

function NewChatDialog({ open, onOpenChange, onPick }: { open: boolean; onOpenChange: (o: boolean) => void; onPick: (id: string) => void }) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-[55] bg-slate-900/40 backdrop-blur-[2px]" />
        <Dialog.Content className="fixed inset-x-3 top-24 z-[56] mx-auto max-w-md rounded-[16px] border border-border bg-surface p-5 shadow-overlay outline-none">
          <Dialog.Title className="text-lg font-semibold">New message</Dialog.Title>
          <Dialog.Description className="mb-4 text-sm text-muted">Choose the customer to message.</Dialog.Description>
          <CustomerPicker
            value={null}
            onChange={(c) => {
              onPick(c.id);
              onOpenChange(false);
            }}
          />
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

// --- page -------------------------------------------------------------------------------

export function Inbox() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const selected = params.get("c");
  const [newOpen, setNewOpen] = useState(false);
  const select = (id: string | null) => router.replace(id ? `${pathname}?c=${id}` : pathname, { scroll: false });

  return (
    <div className="card grid h-[calc(100dvh-17rem)] min-h-[24rem] grid-cols-[minmax(0,1fr)] overflow-hidden p-0 md:h-[calc(100dvh-13rem)] lg:h-[calc(100dvh-11rem)] lg:grid-cols-[320px_minmax(0,1fr)]">
      <aside className={cn("min-h-0 border-border lg:flex lg:flex-col lg:border-r", selected ? "hidden" : "flex flex-col")}>
        <ConversationList selected={selected} onSelect={select} onNew={() => setNewOpen(true)} />
      </aside>
      <section className={cn("min-h-0 flex-col", selected ? "flex" : "hidden lg:flex")} aria-label="Conversation">
        {selected ? (
          <Thread key={selected} customerId={selected} onBack={() => select(null)} />
        ) : (
          <div className="m-auto flex max-w-xs flex-col items-center p-6 text-center">
            <MessageCircle className="size-10 text-primary" aria-hidden />
            <p className="mt-3 font-medium">Pick a conversation</p>
            <p className="mt-1 text-sm text-muted">Replies from customers show up here, with delivery and read receipts for everything you send.</p>
          </div>
        )}
      </section>
      <NewChatDialog open={newOpen} onOpenChange={setNewOpen} onPick={(id) => select(id)} />
    </div>
  );
}
