import { expect, it } from "vitest";

import { formatINR, formatIST } from "./format";

it("formats rupees with Indian grouping", () => {
  expect(formatINR("129900.00")).toBe("₹1,29,900");
  expect(formatINR("1199.20")).toBe("₹1,199.20");
});

it("shows UTC times in IST", () => {
  expect(formatIST("2027-03-31T18:29:59Z")).toContain("11:59");
});
