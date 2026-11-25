import { cn } from "@/lib/utils";

export function Logo({ compact = false, className }: { compact?: boolean; className?: string }) {
  return (
    <span className={cn("flex items-center gap-2.5 font-semibold text-foreground", className)}>
      <span
        aria-hidden
        className="grid size-9 shrink-0 place-items-center rounded-xl bg-primary-strong text-[15px] font-bold text-white shadow-card"
      >
        B
      </span>
      {!compact && <span className="text-[17px] tracking-tight">Biz-Assist</span>}
      {compact && <span className="sr-only">Biz-Assist</span>}
    </span>
  );
}
