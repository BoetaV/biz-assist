// Formatting helpers. Every amount and date in the UI goes through these (CLAUDE.md §5).

const TZ = "Africa/Johannesburg";

const zar = new Intl.NumberFormat("en-ZA", { style: "currency", currency: "ZAR" });
const zarWhole = new Intl.NumberFormat("en-ZA", {
  style: "currency",
  currency: "ZAR",
  maximumFractionDigits: 0,
});
const zarCompact = new Intl.NumberFormat("en-ZA", {
  style: "currency",
  currency: "ZAR",
  notation: "compact",
  maximumFractionDigits: 1,
});
const dateFmt = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: TZ,
});
const timeFmt = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: TZ });
const dayKeyFmt = new Intl.DateTimeFormat("en-CA", { timeZone: TZ });
const pct = new Intl.NumberFormat("en-ZA", { style: "percent", maximumFractionDigits: 1 });

/** The API sends money as decimal strings ("12345.67"); never do maths on the result. */
export type Money = string | number;

function toNumber(value: Money): number {
  const n = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(n)) throw new RangeError(`Not a money value: ${String(value)}`);
  return n;
}

/** `R 12 345,67` */
export function formatZAR(value: Money, opts: { whole?: boolean } = {}): string {
  return (opts.whole ? zarWhole : zar).format(toNumber(value));
}

/** `R 12,3k`, for chart axes only. */
export function formatZARCompact(value: Money): string {
  return zarCompact.format(toNumber(value));
}

/** `24 Nov 2026`, shown in Johannesburg time. */
export function formatDate(value: string | Date): string {
  return dateFmt.format(typeof value === "string" ? new Date(value) : value);
}

/** `14:32`, Johannesburg time. */
export function formatTime(value: string | Date): string {
  return timeFmt.format(typeof value === "string" ? new Date(value) : value);
}

/** `14:32` today, otherwise `24 Nov 2026, 14:32`: for message timestamps. */
export function formatWhen(value: string | Date, now: Date = new Date()): string {
  const d = typeof value === "string" ? new Date(value) : value;
  return dayKeyFmt.format(d) === dayKeyFmt.format(now) ? formatTime(d) : `${formatDate(d)}, ${formatTime(d)}`;
}

/** 0.873 → `87,3%` */
export function formatPercent(ratio: number): string {
  return pct.format(ratio);
}

// --- Input parsing (mirrors backend/app/services/parsing.py) --------------------------

const NBSP = String.fromCharCode(0xa0);
const NNBSP = String.fromCharCode(0x202f);

/**
 * Parse a typed amount ("4 500,00", "R1,250.50", "85.5") into the API's decimal string
 * ("4500.00"). Returns null if it isn't an amount.
 */
export function parseMoneyInput(raw: string): string | null {
  let s = raw.trim().split(NBSP).join("").split(NNBSP).join("").replace(/\s/g, "");
  s = s.replace(/^(ZAR|R)/i, "");
  if (!s || !/^-?[\d.,]+$/.test(s)) return null;
  if (s.includes(",") && s.includes(".")) {
    s = s.lastIndexOf(",") > s.lastIndexOf(".") ? s.replace(/\./g, "").replace(",", ".") : s.replace(/,/g, "");
  } else if (s.includes(",")) {
    const tail = s.slice(s.lastIndexOf(",") + 1);
    s = s.split(",").length === 2 && tail.length <= 2 ? s.replace(",", ".") : s.replace(/,/g, "");
  } else if ((s.match(/\./g) ?? []).length > 1) {
    s = s.replace(/\./g, "");
  }
  if (!/^-?\d+(\.\d+)?$/.test(s)) return null;
  // Round half up to cents on the string, avoiding float error (2.675 -> 2.68).
  const negative = s.startsWith("-");
  const [whole = "0", frac = ""] = s.replace("-", "").split(".");
  let cents = BigInt(whole + (frac + "00").slice(0, 2));
  if ((frac[2] ?? "0") >= "5") cents += 1n;
  const str = cents.toString().padStart(3, "0");
  return `${negative && cents > 0n ? "-" : ""}${str.slice(0, -2)}.${str.slice(-2)}`;
}

/** SA-first phone normalisation to E.164, or null. */
export function normalizePhone(raw: string): string | null {
  let s = raw.replace(/[\s\-().]/g, "").split(NBSP).join("");
  if (s.startsWith("00")) s = "+" + s.slice(2);
  if (s.startsWith("+")) {
    const d = s.slice(1);
    if (!/^\d+$/.test(d)) return null;
    if (d.startsWith("27") && d.length !== 11) return null;
    return d.length >= 8 && d.length <= 15 ? s : null;
  }
  if (!/^\d+$/.test(s)) return null;
  if (s.length === 10 && s.startsWith("0")) return "+27" + s.slice(1);
  if (s.length === 11 && s.startsWith("27")) return "+" + s;
  return null;
}

/** "+27821234567" -> "082 123 4567"; other countries stay international. */
export function formatPhone(e164: string): string {
  const m = /^\+27(\d{2})(\d{3})(\d{4})$/.exec(e164);
  return m ? `0${m[1]} ${m[2]} ${m[3]}` : e164;
}

/** wa.me link for a stored E.164 number. */
export function whatsappLink(e164: string): string {
  return `https://wa.me/${e164.replace("+", "")}`;
}

/** wa.me link with a pre-filled message. Without a number, WhatsApp asks who to send it to. */
export function whatsappMessageLink(e164: string | null, text: string): string {
  const to = e164 ? e164.replace("+", "") : "";
  return `https://wa.me/${to}?text=${encodeURIComponent(text)}`;
}
