import { describe, expect, it } from "vitest";
import { calculateTotals, centsToString, lineNetCents, type TotalsLine } from "./totals";

// Same cases as backend/tests/test_totals.py: the two implementations must agree.
const L = (qty: string, unitPrice: string, discountPct = "0", vatRate = 15): TotalsLine => ({
  qty,
  unitPrice,
  discountPct,
  vatRate,
});
const net = (l: TotalsLine) => centsToString(lineNetCents(l));

describe("totals (mirrors backend)", () => {
  it("single line with VAT", () => {
    const t = calculateTotals([L("1", "4500.00")]);
    expect([t.subtotal, t.vatTotal, t.total]).toEqual(["4500.00", "675.00", "5175.00"]);
  });

  it("fractional qty and discount", () => {
    expect(net(L("2.5", "480.00", "10"))).toBe("1080.00");
    expect(net(L("3", "33.33", "12.5"))).toBe("87.49");
    expect(net(L("2,5", "480.00", "10"))).toBe("1080.00"); // comma decimal from the form
  });

  it("rounds half up", () => {
    expect(net(L("1", "0.005"))).toBe("0.01");
    expect(net(L("0.333", "10.00"))).toBe("3.33");
  });

  it("VAT on the rate subtotal avoids cent drift", () => {
    const t = calculateTotals([L("1", "0.10"), L("1", "0.10"), L("1", "0.10")]);
    expect([t.subtotal, t.vatTotal, t.total]).toEqual(["0.30", "0.05", "0.35"]);
  });

  it("mixed rates", () => {
    const t = calculateTotals([L("2", "100.00"), L("1", "50.00", "0", 0), L("1", "99.99")]);
    expect(t.lineTotals).toEqual(["200.00", "50.00", "99.99"]);
    expect(t.subtotal).toBe("349.99");
    expect(t.vat).toEqual([
      { rate: 15, net: "299.99", vat: "45.00" },
      { rate: 0, net: "50.00", vat: "0.00" },
    ]);
    expect(t.total).toBe("394.99");
  });

  it("matches the API example (4500 + 2.5 x 85.50)", () => {
    const t = calculateTotals([L("1", "4500.00"), L("2.5", "85.50")]);
    expect([t.subtotal, t.vatTotal, t.total]).toEqual(["4713.75", "707.06", "5420.81"]);
  });

  it("empty and invalid input", () => {
    expect(calculateTotals([]).total).toBe("0.00");
    expect(net(L("abc", "10.00"))).toBe("0.00");
    expect(net(L("5", "200.00", "100"))).toBe("0.00");
  });
});
