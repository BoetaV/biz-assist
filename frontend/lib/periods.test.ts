import { describe, expect, it } from "vitest";
import { periodFor } from "./periods";

describe("periodFor", () => {
  const today = new Date(2026, 10, 25); // 25 Nov 2026

  it("handles month ends", () => {
    expect(periodFor("this-month", today)).toEqual(["2026-11-01", "2026-11-25"]);
    expect(periodFor("last-month", today)).toEqual(["2026-10-01", "2026-10-31"]);
    expect(periodFor("vat-period", today)).toEqual(["2026-09-01", "2026-10-31"]);
    expect(periodFor("this-year", today)).toEqual(["2026-01-01", "2026-11-25"]);
  });

  it("crosses the year in January", () => {
    const jan = new Date(2027, 0, 10);
    expect(periodFor("last-month", jan)).toEqual(["2026-12-01", "2026-12-31"]);
    expect(periodFor("vat-period", jan)).toEqual(["2026-11-01", "2026-12-31"]);
  });

  it("knows February", () => {
    expect(periodFor("last-month", new Date(2028, 2, 3))).toEqual(["2028-02-01", "2028-02-29"]);
  });
});
