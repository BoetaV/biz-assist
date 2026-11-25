"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BarChart3, ChevronRight, Loader2, Sparkles } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useSession } from "@/components/layout/AppShell";
import { EmptyState } from "@/components/layout/EmptyState";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { useToast } from "@/components/ui/toast";
import { ApiError, api, queryKeys } from "@/lib/api";
import { formatDate, formatZAR } from "@/lib/format";

function periodOf(offsetMonths: number) {
  const now = new Date(new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Johannesburg" }).format(new Date()));
  now.setUTCDate(1);
  now.setUTCMonth(now.getUTCMonth() + offsetMonths);
  return now.toISOString().slice(0, 7);
}

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const label = (p: string) => `${MONTHS[Number(p.slice(5)) - 1]} ${p.slice(0, 4)}`;

export default function ReportsPage() {
  const qc = useQueryClient();
  const toast = useToast();
  const router = useRouter();
  const { business } = useSession();
  const isAdmin = business.role === "owner" || business.role === "admin";
  const list = useQuery({ queryKey: queryKeys.reports, queryFn: api.reports.list });
  const dash = useQuery({ queryKey: queryKeys.dashboard, queryFn: api.reports.dashboard });
  const lastMonth = periodOf(-1);
  const thisMonth = periodOf(0);

  const generate = useMutation({
    mutationFn: (period: string) => api.reports.generate(period),
    onSuccess: (r) => {
      void qc.invalidateQueries({ queryKey: ["reports"] });
      qc.setQueryData(queryKeys.report(r.period), r);
      router.push(`/reports/${r.period}`);
    },
    onError: (e) => toast(e instanceof ApiError ? e.userMessage : "Couldn't create the report", "error"),
  });

  const reports = list.data ?? [];
  const hasLast = reports.some((r) => r.period === lastMonth);

  return (
    <>
      <PageHeader
        title="Reports"
        description="Your monthly business report: the numbers, what they mean, and three things to do next."
        actions={
          isAdmin && (
            <Button variant="outline" onClick={() => generate.mutate(thisMonth)} disabled={generate.isPending}>
              {generate.isPending && generate.variables === thisMonth ? <Loader2 className="animate-spin" aria-hidden /> : <BarChart3 aria-hidden />}
              {label(thisMonth).split(" ")[0]} so far
            </Button>
          )
        }
      />

      {!hasLast && isAdmin && dash.data?.has_activity && (
        <Card className="mb-4 flex flex-wrap items-center gap-4 p-5">
          <span className="grid size-11 place-items-center rounded-2xl bg-primary-soft text-primary-strong">
            <Sparkles className="size-5" aria-hidden />
          </span>
          <div className="min-w-0 flex-1">
            <p className="font-semibold">Your {label(lastMonth)} report is ready to create</p>
            <p className="text-sm text-muted">
              From now on it&apos;s created automatically on the 1st of each month.
              {dash.data.ai_enabled ? " The summary is written by AI from your figures." : ""}
            </p>
          </div>
          <Button onClick={() => generate.mutate(lastMonth)} disabled={generate.isPending}>
            {generate.isPending && generate.variables === lastMonth && <Loader2 className="animate-spin" aria-hidden />}
            Create report
          </Button>
        </Card>
      )}

      {list.isLoading ? (
        <div className="card h-40 animate-pulse" />
      ) : reports.length === 0 ? (
        <EmptyState
          icon={BarChart3}
          title="No reports yet"
          description="Each month you get your revenue, what you collected, who owes you and three things to do next."
          footnote="Reports are created on the 1st of every month for the month before."
        />
      ) : (
        <Card>
          <ul className="divide-y divide-border">
            {reports.map((r) => (
              <li key={r.period}>
                <Link href={`/reports/${r.period}`} className="flex items-center gap-4 px-5 py-4 hover:bg-surface-muted/70">
                  <span className="min-w-0 flex-1">
                    <span className="block font-medium">
                      {r.label}
                      {r.partial && <span className="ml-2 rounded-full bg-surface-muted px-2 py-0.5 text-xs text-muted">so far</span>}
                    </span>
                    <span className="block text-xs text-muted">Created {formatDate(r.generated_at)}</span>
                  </span>
                  <span className="hidden text-right text-sm sm:block">
                    <span className="block text-xs text-muted">Revenue</span>
                    <span className="money font-semibold">{formatZAR(r.revenue, { whole: true })}</span>
                  </span>
                  <span className="hidden text-right text-sm sm:block">
                    <span className="block text-xs text-muted">Collected</span>
                    <span className="money font-semibold">{formatZAR(r.collected, { whole: true })}</span>
                  </span>
                  <ChevronRight className="size-5 text-muted" aria-hidden />
                </Link>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </>
  );
}
