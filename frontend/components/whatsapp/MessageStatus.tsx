import { AlertCircle, Check, CheckCheck, Clock } from "lucide-react";
import type { WaStatus } from "@/lib/schemas";
import { cn } from "@/lib/utils";

const META: Record<Exclude<WaStatus, "received">, { label: string; icon: typeof Check; className: string }> = {
  queued: { label: "Sending", icon: Clock, className: "text-muted" },
  sent: { label: "Sent", icon: Check, className: "text-muted" },
  delivered: { label: "Delivered", icon: CheckCheck, className: "text-muted" },
  read: { label: "Read", icon: CheckCheck, className: "text-primary-strong" },
  failed: { label: "Failed", icon: AlertCircle, className: "text-danger-text" },
};

/** Delivery status as icon + word (never colour alone, CLAUDE.md §9). */
export function MessageStatus({ status, className }: { status: WaStatus; className?: string }) {
  if (status === "received") return null;
  const m = META[status];
  return (
    <span className={cn("inline-flex items-center gap-1 text-xs font-medium", m.className, className)}>
      <m.icon className="size-3.5" aria-hidden />
      {m.label}
    </span>
  );
}
