import {
  CheckCircle2,
  CircleDashed,
  Clock,
  FileCheck2,
  Send,
  TriangleAlert,
  XCircle,
  type LucideIcon,
} from "lucide-react";
import { cn } from "@/lib/utils";

export type DocumentStatus =
  | "draft"
  | "sent"
  | "partially_paid"
  | "paid"
  | "overdue"
  | "void"
  | "credited"
  | "accepted"
  | "declined"
  | "expired"
  | "converted"
  | "due_soon";

type Tone = "neutral" | "info" | "success" | "warning" | "danger";

// Every status has an icon and a word, never colour alone (WCAG 1.4.1).
const STATUS: Record<DocumentStatus, { label: string; tone: Tone; icon: LucideIcon }> = {
  draft: { label: "Draft", tone: "neutral", icon: CircleDashed },
  sent: { label: "Sent", tone: "info", icon: Send },
  partially_paid: { label: "Part paid", tone: "warning", icon: Clock },
  paid: { label: "Paid", tone: "success", icon: CheckCircle2 },
  overdue: { label: "Overdue", tone: "danger", icon: TriangleAlert },
  void: { label: "Void", tone: "neutral", icon: XCircle },
  credited: { label: "Credited", tone: "neutral", icon: FileCheck2 },
  accepted: { label: "Accepted", tone: "success", icon: CheckCircle2 },
  declined: { label: "Declined", tone: "danger", icon: XCircle },
  expired: { label: "Expired", tone: "neutral", icon: Clock },
  converted: { label: "Invoiced", tone: "info", icon: FileCheck2 },
  due_soon: { label: "Due soon", tone: "warning", icon: Clock },
};

const TONE: Record<Tone, string> = {
  neutral: "bg-surface-muted text-foreground-secondary",
  info: "bg-primary-soft text-primary-strong",
  success: "bg-success-soft text-success-text",
  warning: "bg-warning-soft text-warning-text",
  danger: "bg-danger-soft text-danger-text",
};

export function StatusBadge({ status, className }: { status: DocumentStatus; className?: string }) {
  const { label, tone, icon: Icon } = STATUS[status];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold",
        TONE[tone],
        className,
      )}
    >
      <Icon className="size-3.5" aria-hidden />
      {label}
    </span>
  );
}
