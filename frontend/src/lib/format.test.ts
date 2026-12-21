import { compact, money, moneyFull, pct } from "./format";

describe("format", () => {
  it("shows rupees with Indian units", () => {
    expect(money(950)).toBe("₹950");
    expect(money(12_500)).toBe("₹12.5K");
    expect(money(8_130_040.76)).toBe("₹81.3L");
    expect(money(24_083_319.75)).toBe("₹2.41Cr");
  });
  it("groups full amounts the Indian way", () => {
    expect(moneyFull(3521092.83)).toBe("₹35,21,092.83");
  });
  it("compacts plain counts and percentages", () => {
    expect(compact(3410)).toBe("3.41K");
    expect(pct(5.369511)).toBe("5.37%");
  });
});
