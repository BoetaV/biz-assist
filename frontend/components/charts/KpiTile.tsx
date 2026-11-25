"use client";

import { ArrowDownRight, ArrowUpRight } from "lucide-react";
import { Area, AreaChart, ResponsiveContainer } from "recharts";
import { formatPercent, formatZAR, type Money } from "@/lib/format";
import { cn } from "@/lib/utils";

type KpiTileProps = {
  label: string;
  value: Money;
  /** Change vs the comparison period as a ratio (0.12 = +12%). Null: nothing to compare. */
  delta?: number | null;
  /** Whether an increase is good news (revenue) or bad news (overdue). */
  goodWhenUp?: boolean;
  /** Recent values for the sparkline, oldest first. */
  trend?: readonly number[];
  /** Small caption under the value, e.g. "vs same days last month". */
  note?: string;
  danger?: boolean;
};

export function KpiTile({ label, value, delta, goodWhenUp = true, trend, note, danger }: KpiTileProps) {
  const hasDelta = delta !== undefined && delta !== null;
  const up = hasDelta && delta >= 0;
  const good = up === goodWhenUp;
  const Arrow = up ? ArrowUpRight : ArrowDownRight;
  const data = (trend ?? []).map((v, i) => ({ i, v }));
  const gradientId = `spark-${label.replace(/\W/g, "")}`;

  return (
    <div className="card flex flex-col gap-3 p-4 sm:p-5">
      <div className="flex items-start justify-between gap-2">
        <p className="text-sm font-medium text-muted">{label}</p>
        {hasDelta && (
          <span
            className={cn(
              "inline-flex items-center gap-0.5 rounded-full px-2 py-0.5 text-xs font-semibold money",
              good ? "bg-success-soft text-success-text" : "bg-danger-soft text-danger-text",
            )}
          >
            <Arrow className="size-3.5" aria-hidden />
            <span className="sr-only">{up ? "up" : "down"}</span>
            {formatPercent(Math.abs(delta))}
          </span>
        )}
      </div>
      <div className="flex items-end justify-between gap-3">
        <p
          className={cn(
            "money text-[26px] leading-none font-semibold tracking-tight sm:text-[28px]",
            danger ? "text-danger-text" : "text-foreground",
          )}
        >
          {formatZAR(value, { whole: true })}
        </p>
        {data.length > 1 && (
          <div className="h-10 w-24 shrink-0" aria-hidden>
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={data} margin={{ top: 2, right: 0, bottom: 2, left: 0 }}>
                <defs>
                  <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="var(--primary)" stopOpacity={0.25} />
                    <stop offset="100%" stopColor="var(--primary)" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <Area type="monotone" dataKey="v" stroke="var(--primary)" strokeWidth={2} fill={`url(#${gradientId})`} isAnimationActive={false} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        )}
      </div>
      {note && <p className="text-xs text-muted">{note}</p>}
    </div>
  );
}
