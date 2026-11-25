"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ChevronRight } from "lucide-react";
import Link from "next/link";
import { api, queryKeys } from "@/lib/api";

/** Online payments the owner must deal with: overpaid, or paid on an invoice already closed. */
export function PaymentAttention() {
  const q = useQuery({ queryKey: queryKeys.paymentAttention, queryFn: api.payments.attention, staleTime: 60_000 });
  if (!q.data?.length) return null;
  return (
    <section aria-label="Payments that need attention" className="mb-5 rounded-2xl bg-warning-soft p-4 text-warning-text">
      <p className="flex items-center gap-2 font-semibold">
        <AlertTriangle className="size-5" aria-hidden />
        {q.data.length === 1 ? "An online payment needs your attention" : `${q.data.length} online payments need your attention`}
      </p>
      <ul className="mt-2 flex flex-col gap-1.5 text-sm">
        {q.data.map((l) => (
          <li key={l.id}>
            <Link href={`/invoices/${l.invoice_id}`} className="flex items-center gap-1 hover:underline">
              <span className="min-w-0 flex-1">{l.note}</span>
              <ChevronRight className="size-4 shrink-0" aria-hidden />
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
