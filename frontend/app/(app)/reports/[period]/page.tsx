"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Download, ExternalLink, Loader2, RefreshCw, Sparkles } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { DocumentPreviewFrame } from "@/components/documents/DocumentPreviewFrame";
import { LoadError, Loading } from "@/components/documents/DocumentPages";
import { useSession } from "@/components/layout/AppShell";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { useToast } from "@/components/ui/toast";
import { ApiError, api, openPdfPath, queryKeys } from "@/lib/api";
import { formatDate } from "@/lib/format";

export default function ReportPage() {
  const { period } = useParams<{ period: string }>();
  const qc = useQueryClient();
  const toast = useToast();
  const { business } = useSession();
  const isAdmin = business.role === "owner" || business.role === "admin";
  const report = useQuery({ queryKey: queryKeys.report(period), queryFn: () => api.reports.get(period), retry: false });
  const html = useQuery({
    queryKey: [...queryKeys.report(period), "html", report.data?.generated_at],
    queryFn: () => api.reports.html(period),
    enabled: !!report.data,
    staleTime: Infinity,
  });

  const regenerate = useMutation({
    mutationFn: () => api.reports.generate(period),
    onSuccess: (r) => {
      qc.setQueryData(queryKeys.report(period), r);
      void qc.invalidateQueries({ queryKey: queryKeys.reports });
      toast("Report updated with the latest figures");
    },
    onError: (e) => toast(e instanceof ApiError ? e.userMessage : "Couldn't update the report", "error"),
  });

  if (report.isLoading) return <Loading label="Loading report…" />;
  if (report.error || !report.data) {
    const missing = report.error instanceof ApiError && report.error.status === 404;
    if (missing && isAdmin) {
      return (
        <div className="card mx-auto max-w-md p-8 text-center">
          <p className="font-semibold">No report for this month yet</p>
          <Button className="mt-4" onClick={() => regenerate.mutate()} disabled={regenerate.isPending}>
            {regenerate.isPending && <Loader2 className="animate-spin" aria-hidden />}
            Create it now
          </Button>
        </div>
      );
    }
    return <LoadError error={report.error} back="/reports" noun="Report" />;
  }
  const r = report.data;
  const pdf = (mode: "download" | "view") =>
    openPdfPath(`/reports/monthly/${period}/pdf`, mode, `report-${period}`).catch((e) =>
      toast(e instanceof ApiError ? e.userMessage : "PDF failed", "error"),
    );

  return (
    <>
      <Link href="/reports" className="mb-3 inline-flex items-center gap-1.5 rounded-md text-sm font-medium text-foreground-secondary hover:text-foreground">
        <ArrowLeft className="size-4" aria-hidden /> Reports
      </Link>
      <div className="mb-5 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight sm:text-2xl">
            {r.label}
            {r.metrics.partial && <span className="ml-2 align-middle text-base font-normal text-muted">so far</span>}
          </h1>
          <p className="mt-1 text-sm text-foreground-secondary">Created {formatDate(r.generated_at)}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {isAdmin && (
            <Button variant="ghost" onClick={() => regenerate.mutate()} disabled={regenerate.isPending}>
              {regenerate.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <RefreshCw aria-hidden />}
              Refresh
            </Button>
          )}
          <Button onClick={() => void pdf("download")}>
            <Download aria-hidden /> PDF
          </Button>
          <Button variant="ghost" size="icon" onClick={() => void pdf("view")} aria-label="Open PDF in a new tab">
            <ExternalLink />
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 xl:grid-cols-[380px_minmax(0,1fr)] xl:items-start">
        <div className="flex flex-col gap-4">
          <Card>
            <CardHeader
              title="Summary"
              description={r.narrative_source === "claude" ? "Written by AI from your figures. Check before acting." : "Automatic summary from your figures"}
              action={r.narrative_source === "claude" ? <Sparkles className="size-5 text-primary" aria-label="AI written" /> : undefined}
            />
            <CardBody>
              <p className="text-[15px] leading-relaxed text-foreground">{r.narrative}</p>
            </CardBody>
          </Card>
          <Card>
            <CardHeader title="Three things to do next" />
            <CardBody>
              <ol className="flex flex-col gap-3">
                {r.recommendations.map((rec, i) => (
                  <li key={rec.title} className="flex gap-3">
                    <span className="grid size-6 shrink-0 place-items-center rounded-full bg-primary-strong text-xs font-bold text-white" aria-hidden>
                      {i + 1}
                    </span>
                    <span className="text-sm">
                      <span className="block font-semibold">{rec.title}</span>
                      <span className="text-foreground-secondary">{rec.detail}</span>
                    </span>
                  </li>
                ))}
              </ol>
            </CardBody>
          </Card>
        </div>
        <DocumentPreviewFrame html={html.data} loading={html.isFetching} title={`${r.label} report`} />
      </div>
    </>
  );
}
