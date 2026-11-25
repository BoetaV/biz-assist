"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  type TooltipContentProps,
} from "recharts";
import type { NameType, ValueType } from "recharts/types/component/DefaultTooltipContent";
import { formatZAR, formatZARCompact } from "@/lib/format";

type Point = { month: string; invoiced: number; collected: number };

const SERIES = [
  { key: "invoiced", label: "Invoiced", color: "var(--chart-2)" },
  { key: "collected", label: "Collected", color: "var(--primary)" },
] as const;

/** 12-month revenue invoiced vs cash collected. */
export function RevenueChart({ data }: { data: Point[] }) {
  return (
    <figure className="relative">
      <ul className="mb-3 flex gap-4 text-xs text-muted" aria-hidden>
        {SERIES.map((s) => (
          <li key={s.key} className="flex items-center gap-1.5">
            <span className="size-2.5 rounded-sm" style={{ background: s.color }} />
            {s.label}
          </li>
        ))}
      </ul>
      <div className="h-64 sm:h-72" aria-hidden>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} barGap={3} barCategoryGap="22%" margin={{ left: -8, right: 4 }}>
            <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
            <XAxis
              dataKey="month"
              tickLine={false}
              axisLine={false}
              tick={{ fill: "var(--muted)", fontSize: 12 }}
              interval="preserveStartEnd"
            />
            <YAxis
              tickFormatter={formatZARCompact}
              tickLine={false}
              axisLine={false}
              width={64}
              tick={{ fill: "var(--muted)", fontSize: 12 }}
            />
            <Tooltip cursor={{ fill: "var(--primary-soft)", opacity: 0.6 }} content={ChartTooltip} />
            {SERIES.map((s) => (
              <Bar key={s.key} dataKey={s.key} name={s.label} fill={s.color} radius={[4, 4, 0, 0]} maxBarSize={14} />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
      {/* sr-only on a <table> itself leaks its cells outside the clip; wrap it instead. */}
      <div className="sr-only">
      <table>
        <caption>Revenue invoiced and cash collected per month</caption>
        <thead>
          <tr>
            <th>Month</th>
            <th>Invoiced</th>
            <th>Collected</th>
          </tr>
        </thead>
        <tbody>
          {data.map((d) => (
            <tr key={d.month}>
              <td>{d.month}</td>
              <td>{formatZAR(d.invoiced)}</td>
              <td>{formatZAR(d.collected)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      </div>
    </figure>
  );
}

function ChartTooltip({ active, payload, label }: TooltipContentProps<ValueType, NameType>) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-xl border border-border bg-surface px-3 py-2 text-xs shadow-overlay">
      <p className="mb-1 font-semibold text-foreground">{label}</p>
      {payload.map((p) => (
        <p key={String(p.dataKey)} className="flex items-center gap-2 text-foreground-secondary">
          <span className="size-2 rounded-sm" style={{ background: p.color }} />
          {p.name}
          <span className="money ml-auto pl-3 font-semibold text-foreground">{formatZAR(Number(p.value))}</span>
        </p>
      ))}
    </div>
  );
}
