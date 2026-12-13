"use client";

import { useQuery } from "@tanstack/react-query";
import { Truck } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { EmptyState } from "@/components/layout/EmptyState";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { SearchInput } from "@/components/ui/SearchInput";
import { api, queryKeys } from "@/lib/api";
import { formatDate } from "@/lib/format";
import type { DeliveryFilter } from "@/lib/schemas";
import { cn } from "@/lib/utils";
import { NeedsAttention } from "./NeedsAttention";
import { DeliveryBadge } from "./parts";

const TABS: { id: DeliveryFilter; label: string }[] = [
  { id: "waiting", label: "To deliver" },
  { id: "delivered", label: "Delivered" },
  { id: "attention", label: "Needs attention" },
  { id: "all", label: "All" },
];

export function DeliveriesView() {
  const params = useSearchParams();
  const [tab, setTab] = useState<DeliveryFilter>(params.get("show") === "attention" ? "attention" : "waiting");
  const [q, setQ] = useState("");
  const notes = useQuery({
    queryKey: queryKeys.deliveryList(tab, q),
    queryFn: () => api.deliveries.list(tab, q),
    enabled: tab !== "attention",
  });

  return (
    <>
      <PageHeader title="Deliveries" description="Delivery notes, signatures and anything that doesn't match." />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div role="group" aria-label="Show" className="flex gap-1 overflow-x-auto rounded-xl bg-surface p-1 shadow-card">
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              aria-pressed={tab === t.id}
              onClick={() => setTab(t.id)}
              className={cn(
                "rounded-lg px-3.5 py-2 text-sm font-medium whitespace-nowrap",
                tab === t.id ? "bg-primary-soft text-primary-strong" : "text-foreground-secondary hover:bg-surface-muted",
              )}
            >
              {t.label}
            </button>
          ))}
        </div>
        {tab !== "attention" && (
          <div className="min-w-52 flex-1 sm:max-w-xs">
            <SearchInput value={q} onChange={setQ} placeholder="Number, invoice or customer" label="Search deliveries" />
          </div>
        )}
      </div>

      {tab === "attention" ? (
        <NeedsAttention showEmpty />
      ) : notes.isPending ? (
        <div className="card h-48 animate-pulse" aria-busy aria-label="Loading deliveries" />
      ) : notes.isError ? (
        <p className="card p-5 text-sm text-danger-text">Couldn&apos;t load your deliveries. Refresh to try again.</p>
      ) : notes.data.length === 0 ? (
        q ? (
          <p className="card p-6 text-center text-sm text-muted">No delivery notes match &ldquo;{q}&rdquo;.</p>
        ) : (
          <EmptyState
            icon={Truck}
            title={tab === "waiting" ? "Nothing to deliver" : "No delivery notes yet"}
            description="Open a sent invoice and choose Delivery note. Your customer signs on the driver's phone, or the driver sends a photo of the signed page."
            action={
              <Button asChild>
                <Link href="/invoices">Go to invoices</Link>
              </Button>
            }
          />
        )
      ) : (
        <ul className="card divide-y divide-border">
          {notes.data.map((n) => (
            <li key={n.id}>
              <Link href={`/deliveries/${n.id}`} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-5 py-4 hover:bg-surface-muted">
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-medium">{n.customer_name}</span>
                  <span className="block text-sm text-muted">
                    <span className="money">{n.number}</span> · <span className="money">{n.invoice_number}</span> ·{" "}
                    {n.delivered_at ? `delivered ${formatDate(n.delivered_at)}` : formatDate(n.issue_date)}
                  </span>
                </span>
                <DeliveryBadge note={n} />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
