"use client";

import { useQuery } from "@tanstack/react-query";
import { MessageCircle } from "lucide-react";
import Link from "next/link";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { api, queryKeys } from "@/lib/api";
import { formatWhen } from "@/lib/format";
import type { WaMessage } from "@/lib/schemas";
import { MessageStatus } from "./MessageStatus";

const LABEL: Record<string, string> = {
  invoice: "Invoice sent",
  quote: "Quote sent",
  reminder: "Payment reminder",
  receipt: "Payment receipt",
  statement: "Statement sent",
};

function label(m: WaMessage) {
  return LABEL[m.doc_type ?? ""] ?? "Message";
}

/** What went out on WhatsApp for this document, with delivery and read receipts. */
export function WhatsAppHistory({
  docType,
  docId,
  customerId,
}: {
  docType: "invoice" | "quote";
  docId: string;
  customerId: string;
}) {
  const q = useQuery({
    queryKey: queryKeys.waDocument(docType, docId),
    queryFn: () => api.whatsapp.forDocument(docType, docId),
    // Receipts arrive by webhook: keep an eye out while something is still in flight.
    refetchInterval: (query) =>
      query.state.data?.some((m) => m.status === "queued" || m.status === "sent") ? 10_000 : false,
  });
  if (!q.data?.length) return null;
  return (
    <Card>
      <CardHeader
        title="WhatsApp"
        action={
          <Link
            href={`/whatsapp?c=${customerId}`}
            className="inline-flex items-center gap-1 rounded-md text-sm font-medium text-primary-strong hover:underline"
          >
            <MessageCircle className="size-4" aria-hidden /> Chat
          </Link>
        }
      />
      <CardBody>
        <ul className="flex flex-col divide-y divide-border text-sm">
          {q.data.map((m) => (
            <li key={m.id} className="flex flex-col gap-0.5 py-2.5 first:pt-0 last:pb-0">
              <div className="flex items-center justify-between gap-3">
                <span className="font-medium">{label(m)}</span>
                <MessageStatus status={m.status} />
              </div>
              <span className="text-xs text-muted">
                {formatWhen(m.created_at)}
                {m.template_name ? " · template" : ""}
              </span>
              {m.error && <span className="text-xs text-danger-text">{m.error}</span>}
            </li>
          ))}
        </ul>
      </CardBody>
    </Card>
  );
}
