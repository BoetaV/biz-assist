"use client";

import { useQuery } from "@tanstack/react-query";
import { ChevronRight, Gem } from "lucide-react";
import Link from "next/link";
import { api, queryKeys } from "@/lib/api";
import { formatDate } from "@/lib/format";

/** Settings entry point to Plan & billing, with the one line that matters most. */
export function PlanSummaryCard() {
  const billing = useQuery({ queryKey: queryKeys.billing, queryFn: api.billing.get });
  const b = billing.data;
  const line = !b
    ? "Your plan and this month's usage"
    : b.state === "trial"
      ? `Pro trial until ${formatDate(b.trial_ends_at!)}`
      : b.state === "free"
        ? "Free plan. Upgrade for unlimited invoices and automatic reminders"
        : b.state === "cancelled"
          ? `${b.plan.name}, ends ${formatDate(b.renews_at!)}`
          : `${b.plan.name}, renews ${formatDate(b.renews_at!)}`;

  return (
    <Link
      href="/settings/billing"
      className="card flex items-center gap-4 p-5 transition-colors hover:bg-surface-muted"
    >
      <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-primary-soft text-primary-strong">
        <Gem className="size-5" aria-hidden />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block text-base font-semibold text-foreground">Plan & billing</span>
        <span className="block text-sm text-muted">{line}</span>
      </span>
      <ChevronRight className="size-5 text-muted" aria-hidden />
    </Link>
  );
}
