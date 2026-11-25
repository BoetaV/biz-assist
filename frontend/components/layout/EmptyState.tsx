import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Card } from "@/components/ui/card";

/** Every empty list says what it's for and offers the one obvious first action. */
export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
  footnote,
}: {
  icon: LucideIcon;
  title: string;
  description: string;
  action?: ReactNode;
  footnote?: string;
}) {
  return (
    <Card className="flex flex-col items-center px-6 py-14 text-center sm:py-20">
      <span className="grid size-14 place-items-center rounded-2xl bg-primary-soft text-primary-strong">
        <Icon className="size-7" aria-hidden />
      </span>
      <h2 className="mt-5 text-lg font-semibold text-foreground">{title}</h2>
      <p className="mt-1.5 max-w-sm text-sm text-muted">{description}</p>
      {action && <div className="mt-6">{action}</div>}
      {footnote && <p className="mt-6 text-xs text-muted">{footnote}</p>}
    </Card>
  );
}
