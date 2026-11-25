"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, CheckCheck, Landmark, Loader2, Undo2, Upload } from "lucide-react";
import Link from "next/link";
import { useRef, useState } from "react";
import { EmptyState } from "@/components/layout/EmptyState";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { ApiError, api, queryKeys } from "@/lib/api";
import { formatDate, formatZAR } from "@/lib/format";
import type { BankTxn, BankTxnStatus, InvoiceListItem } from "@/lib/schemas";
import { cn } from "@/lib/utils";

const TABS: { id: BankTxnStatus; label: string }[] = [
  { id: "review", label: "To review" },
  { id: "matched", label: "Matched" },
  { id: "ignored", label: "Ignored" },
];

const SELECT = "h-11 w-full rounded-xl border border-border bg-surface px-3 text-[15px] sm:h-9 sm:w-auto sm:text-sm";

function plural(n: number, one: string, many = `${one}s`) {
  return `${n} ${n === 1 ? one : many}`;
}

/** Pick any open invoice that's owed at least this much. */
function InvoicePicker({
  txn,
  invoices,
  onPick,
  pending,
}: {
  txn: BankTxn;
  invoices: InvoiceListItem[];
  onPick: (invoiceId: string) => void;
  pending: boolean;
}) {
  const [choice, setChoice] = useState("");
  const fits = invoices.filter((i) => Number(i.balance) >= Number(txn.amount));
  if (!fits.length) return <p className="text-sm text-muted">No open invoice is owed {formatZAR(txn.amount)} or more.</p>;
  return (
    <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
      <label htmlFor={`pick-${txn.id}`} className="sr-only">
        Invoice this deposit pays
      </label>
      <select id={`pick-${txn.id}`} value={choice} onChange={(e) => setChoice(e.target.value)} className={SELECT}>
        <option value="">Choose an invoice…</option>
        {fits.map((i) => (
          <option key={i.id} value={i.id}>
            {i.number} · {i.customer_name} · owes {formatZAR(i.balance)}
          </option>
        ))}
      </select>
      <Button size="sm" variant="outline" disabled={!choice || pending} onClick={() => onPick(choice)}>
        Match
      </Button>
    </div>
  );
}

function ReviewRow({ txn, invoices }: { txn: BankTxn; invoices: InvoiceListItem[] }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [choosing, setChoosing] = useState(false);
  const done = (message: string) => {
    void qc.invalidateQueries({ queryKey: ["bank"] });
    void qc.invalidateQueries({ queryKey: queryKeys.invoices });
    toast(message);
  };
  const err = (e: unknown) => toast(e instanceof ApiError ? e.userMessage : "Something went wrong", "error");
  const match = useMutation({
    mutationFn: (invoiceId: string) => api.bank.match(txn.id, invoiceId),
    onSuccess: (t) => done(`Payment recorded on ${t.invoice_number}`),
    onError: err,
  });
  const ignore = useMutation({ mutationFn: () => api.bank.ignore(txn.id), onSuccess: () => done("Ignored"), onError: err });
  const s = txn.suggestion;

  return (
    <li className="flex flex-col gap-3 px-5 py-4">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="truncate font-medium" title={txn.description}>
            {txn.description || "Deposit"}
          </p>
          <p className="text-sm text-muted">{formatDate(txn.posted_on)}</p>
        </div>
        <p className="money text-base font-semibold text-success-text">{formatZAR(txn.amount)}</p>
      </div>

      {s && !choosing ? (
        <div className="flex flex-col gap-3 rounded-xl bg-surface-muted p-3 sm:flex-row sm:items-center">
          <div className="min-w-0 flex-1 text-sm">
            <p>
              <span className="font-semibold">{s.number}</span> · {s.customer_name} · owes{" "}
              <span className="money">{formatZAR(s.balance)}</span>
              <span
                className={cn(
                  "ml-2 rounded-full px-2 py-0.5 text-[11px] font-semibold",
                  s.confidence === "high" ? "bg-success-soft text-success-text" : "bg-warning-soft text-warning-text",
                )}
              >
                {s.confidence === "high" ? "Strong match" : "Possible match"}
              </span>
            </p>
            <p className="mt-0.5 text-xs text-muted">Because: {s.reasons.join(", ")}</p>
          </div>
          <div className="flex gap-2">
            <Button size="sm" onClick={() => match.mutate(s.invoice_id)} disabled={match.isPending}>
              {match.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <Check aria-hidden />}
              Confirm
            </Button>
            <Button size="sm" variant="outline" onClick={() => setChoosing(true)}>
              Other invoice
            </Button>
          </div>
        </div>
      ) : (
        <InvoicePicker txn={txn} invoices={invoices} onPick={(id) => match.mutate(id)} pending={match.isPending} />
      )}

      <div>
        <button
          type="button"
          onClick={() => ignore.mutate()}
          disabled={ignore.isPending}
          className="rounded-md text-sm font-medium text-foreground-secondary hover:text-foreground hover:underline"
        >
          Not an invoice payment, ignore it
        </button>
      </div>
    </li>
  );
}

function ResolvedRow({ txn }: { txn: BankTxn }) {
  const qc = useQueryClient();
  const toast = useToast();
  const undo = useMutation({
    mutationFn: () => (txn.status === "matched" ? api.bank.unmatch(txn.id) : api.bank.restore(txn.id)),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["bank"] });
      void qc.invalidateQueries({ queryKey: queryKeys.invoices });
      toast(txn.status === "matched" ? "Match undone and payment removed" : "Back in To review");
    },
    onError: (e) => toast(e instanceof ApiError ? e.userMessage : "Something went wrong", "error"),
  });
  return (
    <li className="flex flex-wrap items-center gap-3 px-5 py-4">
      <div className="min-w-0 flex-1">
        <p className="truncate font-medium">{txn.description || "Deposit"}</p>
        <p className="text-sm text-muted">
          {formatDate(txn.posted_on)}
          {txn.invoice_id && (
            <>
              {" · paid "}
              <Link href={`/invoices/${txn.invoice_id}`} className="font-medium text-primary-strong hover:underline">
                {txn.invoice_number}
              </Link>
              {txn.customer_name && ` (${txn.customer_name})`}
            </>
          )}
        </p>
      </div>
      <p className="money font-semibold">{formatZAR(txn.amount)}</p>
      <Button size="sm" variant="ghost" onClick={() => undo.mutate()} disabled={undo.isPending}>
        <Undo2 aria-hidden /> {txn.status === "matched" ? "Undo" : "Restore"}
      </Button>
    </li>
  );
}

export function BankView() {
  const qc = useQueryClient();
  const toast = useToast();
  const fileRef = useRef<HTMLInputElement>(null);
  const [tab, setTab] = useState<BankTxnStatus>("review");
  const txns = useQuery({ queryKey: queryKeys.bank(tab), queryFn: () => api.bank.transactions(tab) });
  const open = useQuery({
    queryKey: ["invoices", "list", { status: "unpaid", limit: 200 }],
    queryFn: () => api.invoices.list({ status: "unpaid", limit: 200 }),
    enabled: tab === "review",
  });

  const upload = useMutation({
    mutationFn: api.bank.upload,
    onSuccess: (r) => {
      void qc.invalidateQueries({ queryKey: ["bank"] });
      setTab("review");
      const parts = [
        r.added ? `${plural(r.added, "new deposit")} to review` : "No new deposits",
        r.duplicates && `${r.duplicates} already imported`,
        r.debits_skipped && `${plural(r.debits_skipped, "payment")} out skipped`,
      ].filter(Boolean);
      toast(parts.join(" · "));
    },
    onError: (e) => {
      if (!(e instanceof ApiError && e.isPlanLimit)) toast(e instanceof ApiError ? e.userMessage : "Upload failed", "error");
    },
    onSettled: () => {
      if (fileRef.current) fileRef.current.value = "";
    },
  });

  const strong = (txns.data?.items ?? []).filter((t) => t.status === "review" && t.suggestion?.confidence === "high");
  const confirmAll = useMutation({
    mutationFn: () => api.bank.matchMany(strong.map((t) => [t.id, t.suggestion!.invoice_id])),
    onSuccess: (r) => {
      void qc.invalidateQueries({ queryKey: ["bank"] });
      void qc.invalidateQueries({ queryKey: queryKeys.invoices });
      toast(
        r.failed.length
          ? `${plural(r.matched, "payment")} recorded; ${r.failed.length} couldn't be: ${r.failed[0]?.error}`
          : `${plural(r.matched, "payment")} recorded`,
        r.failed.length ? "error" : "success",
      );
    },
  });

  const counts = txns.data?.counts;
  const items = txns.data?.items ?? [];

  return (
    <>
      <PageHeader
        title="Bank"
        description="Upload your bank statement and match deposits to invoices. Nothing is recorded until you confirm."
        actions={
          <>
            <input
              ref={fileRef}
              type="file"
              accept=".csv,.ofx,.qfx,text/csv"
              className="sr-only"
              id="statement-file"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) upload.mutate(f);
              }}
            />
            <Button onClick={() => fileRef.current?.click()} disabled={upload.isPending}>
              {upload.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <Upload aria-hidden />}
              Upload statement
            </Button>
          </>
        }
      />

      <div role="tablist" aria-label="Deposits" className="mb-4 flex gap-1 overflow-x-auto rounded-xl bg-surface p-1 shadow-card sm:w-fit">
        {TABS.map((t) => (
          <button
            key={t.id}
            role="tab"
            type="button"
            aria-selected={tab === t.id}
            onClick={() => setTab(t.id)}
            className={cn(
              "rounded-lg px-4 py-2 text-sm font-medium whitespace-nowrap",
              tab === t.id ? "bg-primary-soft text-primary-strong" : "text-foreground-secondary hover:bg-surface-muted",
            )}
          >
            {t.label}
            {counts && <span className="ml-1.5 text-xs opacity-80">{counts[t.id] ?? 0}</span>}
          </button>
        ))}
      </div>

      {tab === "review" && strong.length > 1 && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-success-soft px-4 py-3">
          <p className="text-sm text-success-text">
            {plural(strong.length, "deposit")} clearly match an invoice (reference and amount).
          </p>
          <Button size="sm" onClick={() => confirmAll.mutate()} disabled={confirmAll.isPending}>
            {confirmAll.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <CheckCheck aria-hidden />}
            Confirm all {strong.length}
          </Button>
        </div>
      )}

      {txns.isPending ? (
        <div className="card h-48 animate-pulse" aria-busy aria-label="Loading deposits" />
      ) : items.length === 0 ? (
        tab === "review" ? (
          <EmptyState
            icon={Landmark}
            title={counts && (counts.matched || counts.ignored) ? "All caught up" : "Match payments from your bank"}
            description="Download a statement from your internet banking as CSV or OFX and upload it here. We'll suggest which invoice each deposit pays."
            action={
              <Button onClick={() => fileRef.current?.click()}>
                <Upload aria-hidden /> Upload statement
              </Button>
            }
            footnote="Payments out (debits) are skipped. Uploading the same statement twice adds nothing twice."
          />
        ) : (
          <p className="card p-6 text-center text-sm text-muted">Nothing here yet.</p>
        )
      ) : (
        <ul className="card divide-y divide-border">
          {items.map((t) =>
            tab === "review" ? (
              <ReviewRow key={t.id} txn={t} invoices={open.data?.items ?? []} />
            ) : (
              <ResolvedRow key={t.id} txn={t} />
            ),
          )}
        </ul>
      )}
    </>
  );
}
