"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { CheckCircle2, CreditCard, Download, FileX2, Loader2 } from "lucide-react";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { DocumentPreviewFrame } from "@/components/documents/DocumentPreviewFrame";
import { StatusBadge, type DocumentStatus } from "@/components/documents/StatusBadge";
import { Button } from "@/components/ui/button";
import { ApiError, api, queryKeys } from "@/lib/api";
import { formatDate, formatZAR } from "@/lib/format";
import type { PayAction } from "@/lib/schemas";

const BADGES = new Set<string>(["sent", "partially_paid", "paid", "overdue", "void", "accepted", "declined", "expired", "converted"]);

/**
 * What a customer sees when they tap "View invoice" in WhatsApp. No login: the token in the
 * URL is signed by the server and opens this one document, read-only.
 */
export default function PublicDocumentPage() {
  return (
    <Suspense>
      <PublicDocument />
    </Suspense>
  );
}

/** Yoco: go to its hosted checkout. PayFast: post the signed form to PayFast. */
function follow(action: PayAction) {
  if (action.method === "GET") {
    window.location.assign(action.url);
    return;
  }
  const form = Object.assign(document.createElement("form"), { method: "POST", action: action.url });
  for (const [name, value] of Object.entries(action.fields)) {
    form.appendChild(Object.assign(document.createElement("input"), { type: "hidden", name, value }));
  }
  document.body.appendChild(form);
  form.submit();
}

function PublicDocument() {
  const { token } = useParams<{ token: string }>();
  const params = useSearchParams();
  const returned = params.get("paid") ? "paid" : params.get("cancelled") ? "cancelled" : params.get("failed") ? "failed" : null;
  const doc = useQuery({
    queryKey: queryKeys.publicDocument(token),
    queryFn: () => api.publicDocument.get(token),
    retry: false,
    // Back from paying: the provider's confirmation arrives within seconds; watch for it.
    refetchInterval: (q) => (returned === "paid" && q.state.data?.can_pay && q.state.dataUpdateCount < 40 ? 3000 : false),
  });
  const pay = useMutation({ mutationFn: () => api.publicDocument.pay(token), onSuccess: follow });
  const html = useQuery({
    queryKey: [...queryKeys.publicDocument(token), "html"],
    queryFn: () => api.publicDocument.html(token),
    enabled: doc.isSuccess,
  });
  const d = doc.data;
  const pdfHref = `/api/v1/public/documents/${token}/pdf`;

  if (doc.isError) {
    return (
      <main id="main" className="mx-auto flex min-h-dvh max-w-md flex-col items-center justify-center px-6 text-center">
        <FileX2 className="size-10 text-muted" aria-hidden />
        <h1 className="mt-4 text-lg font-semibold">This link isn&apos;t valid any more</h1>
        <p className="mt-1 text-sm text-muted">Ask the business that sent it for a new copy.</p>
      </main>
    );
  }

  const amountLabel = d?.kind === "quote" ? "Quote total" : d?.kind === "statement" ? "Balance owing" : "Amount due";
  const amount = d ? (d.kind === "quote" ? d.total : d.balance) : null;

  return (
    <main id="main" className="mx-auto flex min-h-dvh max-w-5xl flex-col gap-4 px-3 py-5 sm:px-6 sm:py-8">
      <header className="flex items-center gap-3">
        {d?.logo_url ? (
          // eslint-disable-next-line @next/next/no-img-element -- business logo from our own storage
          <img src={d.logo_url} alt="" className="size-11 rounded-xl bg-white object-contain p-1 shadow-card" />
        ) : (
          <span
            aria-hidden
            className="grid size-11 place-items-center rounded-xl text-lg font-bold text-white shadow-card"
            style={{ background: d?.brand_color ?? "var(--primary-strong)" }}
          >
            {d?.business_name[0] ?? ""}
          </span>
        )}
        <div className="min-w-0">
          <p className="truncate font-semibold">{d?.business_name ?? " "}</p>
          <p className="text-xs text-muted">{d ? `${d.title} for ${d.customer_name}` : "Loading…"}</p>
        </div>
      </header>

      {returned && d && (
        <div
          role="status"
          className={
            returned === "paid"
              ? "flex items-start gap-2 rounded-2xl bg-success-soft px-4 py-3 text-sm text-success-text"
              : returned === "failed"
                ? "rounded-2xl bg-danger-soft px-4 py-3 text-sm text-danger-text"
                : "rounded-2xl bg-surface-muted px-4 py-3 text-sm text-foreground-secondary"
          }
        >
          {returned === "paid" ? (
            <>
              <CheckCircle2 className="mt-0.5 size-4 shrink-0" aria-hidden />
              {d.can_pay
                ? "Thank you! We're confirming your payment with the bank. This page updates by itself."
                : `Thank you! Your payment has been received by ${d.business_name}.`}
            </>
          ) : returned === "failed" ? (
            "The payment didn't go through. Please try again, or pay by EFT using the details on the invoice."
          ) : (
            "Payment cancelled. You can pay whenever you're ready."
          )}
        </div>
      )}

      <section className="card flex flex-col gap-4 p-5 sm:flex-row sm:items-center sm:justify-between" aria-label="Summary">
        {d ? (
          <>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-xl font-semibold">
                  {d.title}
                  {d.number ? ` ${d.number}` : ""}
                </h1>
                {BADGES.has(d.status) && <StatusBadge status={d.status as DocumentStatus} />}
              </div>
              <p className="mt-1 text-sm text-foreground-secondary">
                {amountLabel}: <span className="money text-lg font-semibold text-foreground">{amount !== null ? formatZAR(amount) : "–"}</span>
              </p>
              {d.due_date && (
                <p className="text-sm text-muted">
                  {d.kind === "quote" ? "Valid until" : "Due"} {formatDate(d.due_date)}
                </p>
              )}
              {d.kind === "statement" && d.issue_date && <p className="text-sm text-muted">As at {formatDate(d.issue_date)}</p>}
            </div>
            <div className="flex flex-col gap-2 sm:items-end">
              {d.can_pay && (
                <Button size="lg" onClick={() => pay.mutate()} disabled={pay.isPending || pay.isSuccess}>
                  {pay.isPending || pay.isSuccess ? <Loader2 className="animate-spin" aria-hidden /> : <CreditCard aria-hidden />}
                  Pay {amount !== null ? formatZAR(amount) : ""} now
                </Button>
              )}
              <Button asChild size="lg" variant={d.can_pay ? "outline" : "primary"}>
                <a href={pdfHref}>
                  <Download aria-hidden /> Download PDF
                </a>
              </Button>
              {d.can_pay && <p className="text-xs text-muted">Card or instant EFT, through {d.pay_provider === "payfast" ? "PayFast" : "Yoco"}.</p>}
              {pay.error && (
                <p role="alert" className="max-w-xs text-sm text-danger-text">
                  {pay.error instanceof ApiError ? pay.error.userMessage : "Couldn't start the payment. Please try again."}
                </p>
              )}
            </div>
          </>
        ) : (
          <div className="h-16 w-full animate-pulse rounded-xl bg-surface-muted" />
        )}
      </section>

      <DocumentPreviewFrame html={html.data} loading={html.isFetching} title={d ? `${d.title} ${d.number ?? ""}` : "Document"} />

      <p className="pb-4 text-center text-xs text-muted">Sent with Biz-Assist</p>
    </main>
  );
}
