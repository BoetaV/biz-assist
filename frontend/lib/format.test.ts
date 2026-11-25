import { describe, expect, it } from "vitest";
import { formatDate, formatPercent, formatZAR } from "./format";

// Intl uses non-breaking spaces as group separators; normalise them for readable assertions.
const plain = (s: string) => s.replace(/[  ]/g, " ");

describe("formatZAR", () => {
  it("uses the SA format: R, space groups, comma decimals", () => {
    expect(plain(formatZAR(12345.67))).toBe("R 12 345,67");
  });
  it("accepts decimal strings from the API", () => {
    expect(plain(formatZAR("1000000.5"))).toBe("R 1 000 000,50");
  });
  it("can drop cents", () => {
    expect(plain(formatZAR("2499.99", { whole: true }))).toBe("R 2 500");
  });
  it("formats negatives (credit notes)", () => {
    expect(plain(formatZAR(-150))).toMatch(/^-R 150,00$|^R -150,00$|^-R150,00$/);
  });
  it("rejects garbage instead of printing R NaN", () => {
    expect(() => formatZAR("abc")).toThrow(RangeError);
  });
});

describe("formatDate", () => {
  it("shows 24 Nov 2026", () => {
    expect(formatDate("2026-11-24T08:00:00Z")).toBe("24 Nov 2026");
  });
  it("uses Johannesburg time, not UTC", () => {
    // 23:30 UTC is already the next day in SAST (UTC+2).
    expect(formatDate("2026-11-24T23:30:00Z")).toBe("25 Nov 2026");
  });
});

describe("formatPercent", () => {
  it("formats ratios", () => {
    expect(plain(formatPercent(0.873))).toBe("87,3%");
  });
});

import { formatPhone, normalizePhone, parseMoneyInput } from "./format";

describe("parseMoneyInput", () => {
  it.each([
    ["4500", "4500.00"],
    ["4 500,00", "4500.00"],
    ["R 1 234,56", "1234.56"],
    ["1,234.56", "1234.56"],
    ["1.234,56", "1234.56"],
    ["1,234", "1234.00"],
    ["12,5", "12.50"],
    ["85.5", "85.50"],
    ["2.675", "2.68"],
    ["0", "0.00"],
    ["0.004", "0.00"],
    [`R${String.fromCharCode(0xa0)}450,00`, "450.00"],
  ])("%s -> %s", (raw, expected) => {
    expect(parseMoneyInput(raw)).toBe(expected);
  });
  it.each(["", "abc", "R", "12a", "1.2.3,4,5"])("rejects %s", (raw) => {
    expect(parseMoneyInput(raw)).toBeNull();
  });
});

describe("normalizePhone", () => {
  it.each([
    ["082 123 4567", "+27821234567"],
    ["(082) 123-4567", "+27821234567"],
    ["0027 82 123 4567", "+27821234567"],
    ["+254 712 345678", "+254712345678"],
  ])("%s -> %s", (raw, expected) => {
    expect(normalizePhone(raw)).toBe(expected);
  });
  it.each(["12345", "+27 82 123 45", "call me"])("rejects %s", (raw) => {
    expect(normalizePhone(raw)).toBeNull();
  });
  it("formats SA numbers for display", () => {
    expect(formatPhone("+27821234567")).toBe("082 123 4567");
    expect(formatPhone("+254712345678")).toBe("+254712345678");
  });
});

import { formatTime, formatWhen, whatsappMessageLink } from "./format";

describe("message timestamps", () => {
  it("shows Johannesburg time, with the date only when it isn't today", () => {
    // 06:49 UTC = 08:49 SAST
    expect(formatTime("2026-11-25T06:49:00Z")).toBe("08:49");
    const now = new Date("2026-11-25T10:00:00Z");
    expect(formatWhen("2026-11-25T06:49:00Z", now)).toBe("08:49");
    expect(formatWhen("2026-11-24T06:49:00Z", now)).toBe("24 Nov 2026, 08:49");
    // 23:30 UTC on the 24th is already the 25th in Johannesburg.
    expect(formatWhen("2026-11-24T23:30:00Z", now)).toBe("01:30");
  });
});

describe("whatsappMessageLink", () => {
  it("drops the plus and encodes the text", () => {
    expect(whatsappMessageLink("+27821234567", "Hi & bye")).toBe("https://wa.me/27821234567?text=Hi%20%26%20bye");
    expect(whatsappMessageLink(null, "x")).toBe("https://wa.me/?text=x");
  });
});
