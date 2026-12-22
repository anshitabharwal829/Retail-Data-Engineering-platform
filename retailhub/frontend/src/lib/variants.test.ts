import { describe, expect, it } from "vitest";

import type { Variant } from "@/types/catalog";

import { choose, findVariant, initialSelection, optionGroups, optionState } from "./variants";

function v(id: number, attributes: Record<string, string>, stock: Variant["stock_status"] = "in_stock"): Variant {
  return { id, sku: `S${id}`, name: "", attributes, price: "1", regular_price: "1", stock_status: stock, stock_left: null };
}

const variants = [
  v(1, { color: "Black", size: "S" }, "out_of_stock"),
  v(2, { color: "Black", size: "M" }),
  v(3, { color: "Navy", size: "S" }),
  v(4, { color: "Navy", size: "L" }, "low_stock"),
];

describe("variant selection", () => {
  it("groups attribute values in order", () => {
    expect(optionGroups(variants)).toEqual([
      { name: "color", values: ["Black", "Navy"] },
      { name: "size", values: ["S", "M", "L"] },
    ]);
  });

  it("starts on the first variant in stock", () => {
    expect(initialSelection(variants)).toEqual({ color: "Black", size: "M" });
  });

  it("marks sold-out and impossible combinations", () => {
    const selection = { color: "Black", size: "M" };
    expect(optionState(variants, selection, "size", "S")).toBe("sold-out");
    expect(optionState(variants, selection, "size", "L")).toBe("unavailable");
    expect(optionState(variants, selection, "color", "Navy")).toBe("unavailable");
  });

  it("jumps to a real variant when a choice does not combine", () => {
    expect(choose(variants, { color: "Black", size: "M" }, "color", "Navy")).toEqual({ color: "Navy", size: "S" });
    expect(choose(variants, { color: "Navy", size: "S" }, "size", "L")).toEqual({ color: "Navy", size: "L" });
  });

  it("finds the variant for a full selection", () => {
    expect(findVariant(variants, { color: "Navy", size: "L" })?.id).toBe(4);
  });
});
