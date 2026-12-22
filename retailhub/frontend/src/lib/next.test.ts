import { expect, it } from "vitest";

import { safeNext } from "./next";

it("only allows same-site redirects", () => {
  expect(safeNext("/account")).toBe("/account");
  expect(safeNext(null)).toBe("/");
  expect(safeNext("https://evil.example")).toBe("/");
  expect(safeNext("//evil.example")).toBe("/");
});
