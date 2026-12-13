"use client";

import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, CircleSlash, PackageCheck, PackageMinus, ScanSearch, Truck, TriangleAlert, type LucideIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { api, queryKeys } from "@/lib/api";
import type { DeliveryListItem } from "@/lib/schemas";
import { cn } from "@/lib/utils";

const TONE = {
  info: "bg-primary-soft text-primary-strong",
  success: "bg-success-soft text-success-text",
  warning: "bg-warning-soft text-warning-text",
  danger: "bg-danger-soft text-danger-text",
  neutral: "bg-surface-muted text-foreground-secondary",
} as const;

const STATUS: Record<DeliveryListItem["status"], { label: string; tone: keyof typeof TONE; icon: LucideIcon }> = {
  issued: { label: "Ready to go", tone: "neutral", icon: PackageCheck },
  out_for_delivery: { label: "On the way", tone: "info", icon: Truck },
  delivered: { label: "Delivered", tone: "success", icon: CheckCircle2 },
  partially_delivered: { label: "Short delivery", tone: "warning", icon: PackageMinus },
  disputed: { label: "Problem reported", tone: "danger", icon: TriangleAlert },
  cancelled: { label: "Cancelled", tone: "neutral", icon: CircleSlash },
};

/** Icon and words, never colour alone. */
export function DeliveryBadge({ note }: { note: Pick<DeliveryListItem, "status" | "needs_check"> }) {
  const s =
    note.needs_check && note.status !== "disputed"
      ? ({ label: "Check quantities", tone: "warning", icon: ScanSearch } as const)
      : STATUS[note.status];
  const Icon = s.icon;
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs font-semibold whitespace-nowrap", TONE[s.tone])}>
      <Icon className="size-3.5" aria-hidden />
      {s.label}
    </span>
  );
}

/** A signature or photo. Private, so it's fetched with the user's session, not linked to. */
export function DeliveryImage({ noteId, fileId, alt }: { noteId: string; fileId: string; alt: string }) {
  const q = useQuery({
    queryKey: queryKeys.deliveryFile(noteId, fileId),
    queryFn: () => api.deliveries.file(noteId, fileId),
    staleTime: Infinity,
  });
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!q.data) return;
    const u = URL.createObjectURL(q.data);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [q.data]);
  if (q.isError) return <p className="text-sm text-danger-text">Couldn&apos;t load this picture.</p>;
  if (!url) return <div className="h-40 animate-pulse rounded-xl bg-surface-muted" aria-busy aria-label="Loading picture" />;
  return (
    <a href={url} target="_blank" rel="noopener noreferrer" className="block overflow-hidden rounded-xl border border-border bg-white">
      {/* eslint-disable-next-line @next/next/no-img-element -- a private blob, not an optimisable URL */}
      <img src={url} alt={alt} className="max-h-96 w-full object-contain" />
    </a>
  );
}
