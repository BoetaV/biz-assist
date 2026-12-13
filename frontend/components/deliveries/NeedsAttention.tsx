"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ChevronRight, CreditCard, Landmark, PackageMinus, ScanSearch, Undo2, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { api, queryKeys } from "@/lib/api";
import type { AttentionItem } from "@/lib/schemas";

const ICON: Record<AttentionItem["kind"], LucideIcon> = {
  disputed: AlertTriangle,
  check_photo: ScanSearch,
  short_delivery: PackageMinus,
  payment: CreditCard,
  refund: Undo2,
  bank: Landmark,
};

/** Only what a person must decide; everything else happens by itself. */
export function NeedsAttention({ showEmpty = false, limit }: { showEmpty?: boolean; limit?: number }) {
  const q = useQuery({ queryKey: queryKeys.attention, queryFn: api.deliveries.attention, staleTime: 30_000 });
  const all = q.data ?? [];
  if (!all.length) {
    return showEmpty && q.isSuccess ? (
      <p className="card p-6 text-center text-sm text-muted">Nothing needs your attention. Deliveries, invoices and payments all match.</p>
    ) : null;
  }
  const items = limit ? all.slice(0, limit) : all;
  return (
    <section aria-labelledby="attention-title" className="card mb-5 overflow-hidden">
      <h2 id="attention-title" className="flex items-center gap-2 bg-warning-soft px-5 py-3 text-sm font-semibold text-warning-text">
        <AlertTriangle className="size-4" aria-hidden />
        Needs attention ({all.length})
      </h2>
      <ul className="divide-y divide-border">
        {items.map((i, n) => {
          const Icon = ICON[i.kind];
          return (
            <li key={`${i.kind}-${i.delivery_note_id ?? i.invoice_id ?? n}`}>
              <Link href={i.href} className="flex items-center gap-3 px-5 py-3 hover:bg-surface-muted">
                <Icon className="size-5 shrink-0 text-warning-text" aria-hidden />
                <span className="min-w-0 flex-1 text-sm">
                  <span className="block font-medium">{i.title}</span>
                  <span className="block text-muted">{i.detail}</span>
                </span>
                <ChevronRight className="size-4 shrink-0 text-muted" aria-hidden />
              </Link>
            </li>
          );
        })}
      </ul>
      {items.length < all.length && (
        <Link href="/deliveries?show=attention" className="block border-t border-border px-5 py-2.5 text-center text-sm font-semibold text-primary-strong hover:underline">
          Show all {all.length}
        </Link>
      )}
    </section>
  );
}
