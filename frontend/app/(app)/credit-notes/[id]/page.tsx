"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Download, ExternalLink, Receipt } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { DocumentPreviewFrame } from "@/components/documents/DocumentPreviewFrame";
import { LoadError, Loading } from "@/components/documents/DocumentPages";
import { Button } from "@/components/ui/button";
import { Card, CardBody } from "@/components/ui/card";
import { useToast } from "@/components/ui/toast";
import { ApiError, api, openPdf, queryKeys } from "@/lib/api";
import { formatDate, formatZAR } from "@/lib/format";

export default function CreditNotePage() {
  const { id } = useParams<{ id: string }>();
  const toast = useToast();
  const query = useQuery({ queryKey: queryKeys.creditNote(id), queryFn: () => api.creditNotes.get(id) });
  const html = useQuery({
    queryKey: [...queryKeys.creditNote(id), "html"],
    queryFn: () => api.creditNotes.html(id),
    staleTime: Infinity,
  });

  if (query.isLoading) return <Loading label="Loading credit note…" />;
  if (query.error || !query.data) return <LoadError error={query.error} back="/invoices" noun="Credit note" />;
  const cn = query.data;

  const pdf = (mode: "download" | "view") =>
    openPdf("credit_note", cn.id, mode).catch((e) => toast(e instanceof ApiError ? e.userMessage : "PDF failed", "error"));

  return (
    <>
      <Link
        href={`/invoices/${cn.invoice_id}`}
        className="mb-3 inline-flex items-center gap-1.5 rounded-md text-sm font-medium text-foreground-secondary hover:text-foreground"
      >
        <ArrowLeft className="size-4" aria-hidden /> {cn.invoice_number}
      </Link>
      <div className="mb-5 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight sm:text-2xl">{cn.number}</h1>
          <p className="mt-1 text-sm text-foreground-secondary">
            Credit note for{" "}
            <Link href={`/customers/${cn.customer.id}`} className="font-medium text-foreground hover:underline">
              {cn.customer.name}
            </Link>{" "}
            · <span className="money">-{formatZAR(cn.total)}</span>
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" onClick={() => void pdf("download")}>
            <Download aria-hidden /> PDF
          </Button>
          <Button variant="ghost" size="icon" onClick={() => void pdf("view")} aria-label="Open PDF in a new tab">
            <ExternalLink />
          </Button>
        </div>
      </div>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 xl:grid-cols-[minmax(0,1fr)_340px] xl:items-start">
        <DocumentPreviewFrame html={html.data} loading={html.isFetching} title={cn.number} className="order-2 xl:order-1" />
        <Card className="order-1 xl:order-2">
          <CardBody>
            <dl className="flex flex-col gap-2 text-sm">
              <div className="flex justify-between">
                <dt className="text-muted">Date</dt>
                <dd>{formatDate(cn.issue_date)}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-muted">Against</dt>
                <dd>
                  <Link href={`/invoices/${cn.invoice_id}`} className="money inline-flex items-center gap-1 font-medium hover:underline">
                    <Receipt className="size-3.5" aria-hidden /> {cn.invoice_number}
                  </Link>
                </dd>
              </div>
              <div className="flex justify-between border-t border-border pt-2 text-base font-semibold">
                <dt>Credit total</dt>
                <dd className="money">{formatZAR(cn.total)}</dd>
              </div>
            </dl>
            <p className="mt-4 rounded-xl bg-surface-muted px-3 py-2.5 text-[13px] text-foreground-secondary">
              <span className="font-medium text-foreground">Reason:</span> {cn.reason}
            </p>
          </CardBody>
        </Card>
      </div>
    </>
  );
}
