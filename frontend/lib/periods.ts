// Reporting periods as local (Johannesburg) ISO dates.

export type PeriodPreset = "this-month" | "last-month" | "vat-period" | "this-year";

const iso = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

/** Periods in local (Johannesburg) dates. */
export function periodFor(preset: PeriodPreset, today = new Date()): [string, string] {
  const y = today.getFullYear();
  const m = today.getMonth();
  switch (preset) {
    case "this-month":
      return [iso(new Date(y, m, 1)), iso(today)];
    case "last-month":
      return [iso(new Date(y, m - 1, 1)), iso(new Date(y, m, 0))];
    case "vat-period":
      // The last two complete months: most small vendors file every two months.
      return [iso(new Date(y, m - 2, 1)), iso(new Date(y, m, 0))];
    case "this-year":
      return [iso(new Date(y, 0, 1)), iso(today)];
  }
}
