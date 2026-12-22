import type { Variant } from "@/types/catalog";

export type Selection = Record<string, string>;

/** Attribute names in the order they first appear, with their values. */
export function optionGroups(variants: Variant[]): { name: string; values: string[] }[] {
  const groups = new Map<string, string[]>();
  for (const v of variants) {
    for (const [name, value] of Object.entries(v.attributes)) {
      const values = groups.get(name) ?? [];
      if (!values.includes(value)) values.push(value);
      groups.set(name, values);
    }
  }
  return [...groups].map(([name, values]) => ({ name, values }));
}

const matches = (v: Variant, selection: Selection) =>
  Object.entries(selection).every(([k, val]) => v.attributes[k] === val);

export function findVariant(variants: Variant[], selection: Selection): Variant | undefined {
  return variants.find((v) => matches(v, selection));
}

/** Start on the first variant that can be bought. */
export function initialSelection(variants: Variant[]): Selection {
  const first = variants.find((v) => v.stock_status !== "out_of_stock") ?? variants[0];
  return first ? { ...first.attributes } : {};
}

/**
 * How a value looks next to the current choice of the other attributes:
 * "available", "sold-out" (exists but no stock) or "unavailable" (no such combination).
 */
export function optionState(
  variants: Variant[],
  selection: Selection,
  name: string,
  value: string,
): "available" | "sold-out" | "unavailable" {
  const candidate = findVariant(variants, { ...selection, [name]: value });
  if (!candidate) return "unavailable";
  return candidate.stock_status === "out_of_stock" ? "sold-out" : "available";
}

/**
 * Choose a value. If it does not combine with the other current choices, jump to
 * the closest variant that has it (preferring one in stock).
 */
export function choose(variants: Variant[], selection: Selection, name: string, value: string): Selection {
  const wanted = { ...selection, [name]: value };
  if (findVariant(variants, wanted)) return wanted;
  const withValue = variants.filter((v) => v.attributes[name] === value);
  const score = (v: Variant) =>
    Object.entries(selection).filter(([k, val]) => v.attributes[k] === val).length +
    (v.stock_status === "out_of_stock" ? 0 : 0.5);
  const best = withValue.sort((a, b) => score(b) - score(a))[0];
  return best ? { ...best.attributes } : wanted;
}
