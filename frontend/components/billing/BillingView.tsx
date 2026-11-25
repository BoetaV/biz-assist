"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Loader2 } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { useSession } from "@/components/layout/AppShell";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { useToast } from "@/components/ui/toast";
import { ApiError, api, queryKeys } from "@/lib/api";
import { formatDate, formatZAR } from "@/lib/format";
import type { Billing, Checkout, Plan, PlanId } from "@/lib/schemas";
import { cn } from "@/lib/utils";

const RANK: Record<PlanId, number> = { free: 0, starter: 1, pro: 2 };

/** Hand the browser to PayFast with the signed subscription form. */
function submitCheckout({ action, fields }: Checkout) {
  const form = Object.assign(document.createElement("form"), { method: "POST", action });
  for (const [name, value] of Object.entries(fields)) {
    form.appendChild(Object.assign(document.createElement("input"), { type: "hidden", name, value }));
  }
  document.body.appendChild(form);
  form.submit();
}

function StateBadge({ billing }: { billing: Billing }) {
  const { state } = billing;
  const [text, tone] =
    state === "trial"
      ? [`Free trial until ${formatDate(billing.trial_ends_at!)}`, "info"]
      : state === "active"
        ? [`Renews ${formatDate(billing.renews_at!)}`, "ok"]
        : state === "cancelled"
          ? [`Cancelled, ends ${formatDate(billing.renews_at!)}`, "warn"]
          : state === "past_due"
            ? ["Payment overdue", "bad"]
            : ["Free plan", "info"];
  return (
    <span
      className={cn(
        "rounded-full px-2.5 py-1 text-xs font-semibold",
        tone === "ok" && "bg-success-soft text-success-text",
        tone === "warn" && "bg-warning-soft text-warning-text",
        tone === "bad" && "bg-danger-soft text-danger-text",
        tone === "info" && "bg-primary-soft text-primary-strong",
      )}
    >
      {text}
    </span>
  );
}

function UsageMeter({ label, used, limit }: { label: string; used: number; limit: number | null }) {
  const ratio = limit ? Math.min(used / limit, 1) : 0;
  const full = limit !== null && used >= limit;
  return (
    <div>
      <div className="flex items-baseline justify-between gap-2 text-sm">
        <span className="text-foreground-secondary first-letter:uppercase">{label}</span>
        <span className={cn("money font-medium", full ? "text-danger-text" : "text-foreground")}>
          {limit === null ? `${used} · unlimited` : limit === 0 ? "Not included" : `${used} of ${limit}`}
          {full && limit !== 0 && <span className="sr-only"> (limit reached)</span>}
        </span>
      </div>
      {limit !== null && limit > 0 && (
        <div
          className="mt-1.5 h-2 overflow-hidden rounded-full bg-surface-muted"
          role="progressbar"
          aria-label={label}
          aria-valuemin={0}
          aria-valuemax={limit}
          aria-valuenow={Math.min(used, limit)}
        >
          <div
            className={cn("h-full rounded-full", full ? "bg-danger" : ratio > 0.8 ? "bg-warning" : "bg-primary")}
            style={{ width: `${Math.max(ratio * 100, used ? 4 : 0)}%` }}
          />
        </div>
      )}
    </div>
  );
}

function PlanCard({
  plan,
  billing,
  isOwner,
  pending,
  onChoose,
}: {
  plan: Plan;
  billing: Billing;
  isOwner: boolean;
  pending: boolean;
  onChoose: (id: PlanId) => void;
}) {
  // The plan they pay for (or Free) is "current"; during a trial nothing is paid for yet.
  const current = billing.state === "trial" ? null : (billing.paid_plan ?? "free");
  const isCurrent = plan.id === current && billing.state !== "cancelled";
  const verb = current && RANK[plan.id] < RANK[current as PlanId] ? "Switch to" : "Upgrade to";

  return (
    <div
      className={cn(
        "flex flex-col rounded-2xl border bg-surface p-5",
        plan.id === "starter" ? "border-primary ring-1 ring-primary" : "border-border",
      )}
    >
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-base font-semibold">{plan.name}</h3>
        {plan.id === "starter" && (
          <span className="rounded-full bg-primary-soft px-2 py-0.5 text-[11px] font-semibold text-primary-strong">Most popular</span>
        )}
      </div>
      <p className="mt-0.5 text-sm text-muted">{plan.tagline}</p>
      <p className="mt-4">
        <span className="money text-[28px] font-semibold tracking-tight">{formatZAR(plan.price, { whole: true })}</span>
        <span className="text-sm text-muted"> /month</span>
      </p>
      <ul className="mt-4 flex flex-1 flex-col gap-2 text-sm">
        {plan.highlights.map((h) => (
          <li key={h} className="flex gap-2">
            <Check className="mt-0.5 size-4 shrink-0 text-success" aria-hidden />
            {h}
          </li>
        ))}
      </ul>
      <div className="mt-5">
        {isCurrent ? (
          <Button variant="outline" className="w-full" disabled>
            Current plan
          </Button>
        ) : plan.id === "free" ? null : (
          <Button
            className="w-full"
            variant={plan.id === "starter" ? "primary" : "secondary"}
            disabled={!isOwner || !billing.billing_enabled || pending}
            onClick={() => onChoose(plan.id)}
          >
            {pending && <Loader2 className="animate-spin" aria-hidden />}
            {verb} {plan.name}
          </Button>
        )}
      </div>
    </div>
  );
}

export function BillingView() {
  const { business } = useSession();
  const isOwner = business.role === "owner";
  const qc = useQueryClient();
  const toast = useToast();
  const params = useSearchParams();
  const returned = params.get("checkout");
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [pollUntil] = useState(() => (returned === "success" ? Date.now() + 90_000 : 0));

  const billing = useQuery({
    queryKey: queryKeys.billing,
    queryFn: api.billing.get,
    // Back from PayFast: the notification usually lands within seconds; watch for it.
    refetchInterval: (q) =>
      Date.now() < pollUntil && !["active", "past_due"].includes(q.state.data?.state ?? "") ? 4000 : false,
  });

  const err = (e: unknown) => toast(e instanceof ApiError ? e.userMessage : "Something went wrong", "error");
  const checkout = useMutation({ mutationFn: api.billing.checkout, onSuccess: submitCheckout, onError: err });
  const cancel = useMutation({
    mutationFn: api.billing.cancel,
    onSuccess: (b) => {
      qc.setQueryData(queryKeys.billing, b);
      setConfirmCancel(false);
      toast(`Cancelled. You keep ${b.plan.name} until ${formatDate(b.renews_at!)}.`);
    },
    onError: err,
  });

  useEffect(() => {
    if (returned === "cancelled") toast("Checkout cancelled. Nothing was charged.", "error");
  }, [returned, toast]);

  if (billing.isPending) {
    return <div className="card h-64 animate-pulse" aria-busy aria-label="Loading your plan" />;
  }
  if (billing.isError) {
    return <p className="card p-5 text-sm text-danger-text">Couldn&apos;t load your plan. Refresh to try again.</p>;
  }
  const b = billing.data;
  const confirming = returned === "success" && !["active", "past_due"].includes(b.state);

  return (
    <div className="flex flex-col gap-5">
      {confirming && (
        <p role="status" className="flex items-center gap-2 rounded-2xl bg-primary-soft px-4 py-3 text-sm text-primary-strong">
          <Loader2 className="size-4 animate-spin" aria-hidden />
          Thanks! We&apos;re waiting for PayFast to confirm your payment. This usually takes under a minute.
        </p>
      )}

      <Card>
        <CardHeader
          title={`${b.plan.name} plan`}
          description={b.state === "trial" ? "You're trying every Pro feature. No card needed." : b.plan.tagline}
          action={<StateBadge billing={b} />}
        />
        <CardBody className="flex flex-col gap-4">
          {b.usage.map((u) => (
            <UsageMeter key={u.quota} label={`${u.label} this month`} used={u.used} limit={u.limit} />
          ))}
          <p className="text-xs text-muted">
            Allowances reset on {formatDate(b.usage_resets_at)}. Drafts, customers and products are always unlimited.
          </p>
          {b.state === "trial" && (
            <p className="rounded-xl bg-surface-muted px-4 py-3 text-sm text-foreground-secondary">
              After your trial you move to Free automatically. Nothing is charged unless you choose a plan.
            </p>
          )}
          {b.state === "past_due" && (
            <p role="alert" className="rounded-xl bg-danger-soft px-4 py-3 text-sm text-danger-text">
              Your last payment didn&apos;t go through. PayFast will try again; check your card to keep {b.plan.name}.
            </p>
          )}
        </CardBody>
      </Card>

      <section aria-labelledby="plans-heading">
        <h2 id="plans-heading" className="mb-3 text-base font-semibold">
          Plans
        </h2>
        <div className="grid gap-4 md:grid-cols-3">
          {b.plans.map((p) => (
            <PlanCard
              key={p.id}
              plan={p}
              billing={b}
              isOwner={isOwner}
              pending={checkout.isPending && checkout.variables === p.id}
              onChoose={(id) => checkout.mutate(id)}
            />
          ))}
        </div>
        <p className="mt-3 text-xs text-muted">
          Prices include VAT. Billed monthly by PayFast (card or debit order); cancel any time and keep your plan to the end
          of the month you&apos;ve paid for.
        </p>
        {!isOwner && <p className="mt-2 text-sm text-foreground-secondary">Only the business owner can change the plan.</p>}
        {!b.billing_enabled && (
          <p className="mt-2 text-sm text-foreground-secondary">
            Online upgrades aren&apos;t switched on for this server yet.
          </p>
        )}
      </section>

      {isOwner && b.state === "active" && b.billing_enabled && (
        <div className="text-sm">
          <button
            type="button"
            onClick={() => setConfirmCancel(true)}
            className="rounded-md font-medium text-danger-text hover:underline"
          >
            Cancel subscription
          </button>
        </div>
      )}

      <ConfirmDialog
        open={confirmCancel}
        onOpenChange={setConfirmCancel}
        title="Cancel your subscription?"
        description={`You keep ${b.plan.name} until ${b.renews_at ? formatDate(b.renews_at) : "the end of this month"}, then move to Free. Your invoices, customers and history stay.`}
        confirmLabel="Cancel subscription"
        pending={cancel.isPending}
        onConfirm={() => cancel.mutate()}
      />
    </div>
  );
}
