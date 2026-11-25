import { formatPercent, formatZAR } from "@/lib/format";

type Bucket = { bucket: string; amount: number };

/**
 * Debtors age analysis (Current / 30 / 60 / 90 / 120+). Plain HTML bars rather than an SVG
 * chart: readable at 360px, every row labelled with its amount and share.
 */
export function AgeingBar({ data }: { data: Bucket[] }) {
  const total = data.reduce((s, b) => s + b.amount, 0);
  const max = Math.max(...data.map((b) => b.amount), 1);

  return (
    <dl className="grid grid-cols-[auto_1fr_auto] items-center gap-x-3 gap-y-3.5 sm:grid-cols-[auto_1fr_auto_auto]">
      {data.map((b) => {
        const share = total ? b.amount / total : 0;
        return (
          <div key={b.bucket} className="contents">
            <dt className="text-sm text-foreground-secondary">{b.bucket}</dt>
            <div className="h-2.5 overflow-hidden rounded-full bg-primary-soft" aria-hidden>
              <div className="h-full rounded-full bg-primary" style={{ width: `${(b.amount / max) * 100}%` }} />
            </div>
            <dd className="money text-right text-sm font-semibold text-foreground">
              {formatZAR(b.amount, { whole: true })}
            </dd>
            <dd className="money hidden text-right text-xs text-muted sm:block">{formatPercent(share)}</dd>
          </div>
        );
      })}
    </dl>
  );
}
