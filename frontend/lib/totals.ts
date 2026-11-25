// Client mirror of backend/app/services/totals.py for instant totals while editing.
// Integer maths on cents (BigInt), never floats. The server recalculates on save and is
// authoritative; tests in totals.test.ts use the same cases as the backend's.

export type TotalsLine = {
  qty: string; // "2.5" or "2,5"
  unitPrice: string; // "4500.00" (API decimal string)
  discountPct: string; // "10" / "12,5" / ""
  vatRate: number; // 15 or 0
};

export type ClientTotals = {
  lineTotals: string[];
  subtotal: string;
  vatTotal: string;
  total: string;
  vat: { rate: number; net: string; vat: string }[];
};

/** "2,5" -> 2500n with `places` = 3 (fixed-point), rounding half up like the API's input
 *  quantisation. Invalid input counts as 0. */
function fixed(value: string, places: number): bigint {
  const s = value.trim().replace(",", ".");
  if (!/^\d+(\.\d+)?$/.test(s)) return 0n;
  const [whole = "0", frac = ""] = s.split(".");
  const padded = frac + "0".repeat(places + 1);
  const n = BigInt(whole + padded.slice(0, places));
  return padded[places]! >= "5" ? n + 1n : n;
}

/** Round a non-negative numerator/denominator to the nearest integer, halves up. */
function divRound(n: bigint, d: bigint): bigint {
  return (2n * n + d) / (2n * d);
}

export function centsToString(c: bigint): string {
  const neg = c < 0n;
  const s = (neg ? -c : c).toString().padStart(3, "0");
  return `${neg ? "-" : ""}${s.slice(0, -2)}.${s.slice(-2)}`;
}

export function lineNetCents(l: TotalsLine): bigint {
  const qty = fixed(l.qty, 3); // thousandths
  const price = fixed(l.unitPrice, 2); // cents
  const disc = fixed(l.discountPct || "0", 2); // basis points of a percent (12.5% = 1250)
  // qty/1000 x price x (1 - disc/10000)
  return divRound(qty * price * (10000n - disc), 1000n * 10000n);
}

export function calculateTotals(lines: TotalsLine[]): ClientTotals {
  const nets = lines.map(lineNetCents);
  const byRate = new Map<number, bigint>();
  lines.forEach((l, i) => byRate.set(l.vatRate, (byRate.get(l.vatRate) ?? 0n) + nets[i]!));
  const vat = [...byRate.entries()]
    .sort(([a], [b]) => b - a)
    .map(([rate, net]) => ({ rate, net, vat: divRound(net * BigInt(Math.round(rate * 100)), 10000n) }));
  const subtotal = nets.reduce((a, b) => a + b, 0n);
  const vatTotal = vat.reduce((a, b) => a + b.vat, 0n);
  return {
    lineTotals: nets.map(centsToString),
    subtotal: centsToString(subtotal),
    vatTotal: centsToString(vatTotal),
    total: centsToString(subtotal + vatTotal),
    vat: vat.map((v) => ({ rate: v.rate, net: centsToString(v.net), vat: centsToString(v.vat) })),
  };
}
