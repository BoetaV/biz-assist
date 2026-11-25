"use client";

import { Cell, Pie, PieChart, ResponsiveContainer } from "recharts";
import { formatPercent } from "@/lib/format";

/** A single ratio (e.g. collection rate) as a donut with the value in the middle. */
export function DonutStat({ ratio, label, caption }: { ratio: number; label: string; caption?: string }) {
  const clamped = Math.min(Math.max(ratio, 0), 1);
  const data = [
    { name: "value", v: clamped },
    { name: "rest", v: 1 - clamped },
  ];
  return (
    <figure className="flex flex-col items-center">
      <div className="relative size-44" aria-hidden>
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie
              data={data}
              dataKey="v"
              innerRadius="72%"
              outerRadius="100%"
              startAngle={90}
              endAngle={-270}
              stroke="none"
              isAnimationActive={false}
            >
              <Cell fill="var(--primary)" />
              <Cell fill="var(--primary-soft)" />
            </Pie>
          </PieChart>
        </ResponsiveContainer>
        <div className="absolute inset-0 grid place-items-center">
          <span className="money text-[28px] font-semibold text-foreground">{formatPercent(clamped)}</span>
        </div>
      </div>
      <figcaption className="mt-3 text-center">
        <span className="sr-only">
          {label}: {formatPercent(clamped)}.
        </span>
        <span aria-hidden className="text-sm font-medium text-foreground">
          {label}
        </span>
        {caption && <span className="mt-0.5 block text-xs text-muted">{caption}</span>}
      </figcaption>
    </figure>
  );
}
