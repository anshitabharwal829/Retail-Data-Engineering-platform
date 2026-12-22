import { type FormEvent } from "react";
import { Link } from "react-router";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import type { useFilterParams } from "@/hooks/useFilterParams";
import type { FacetValue } from "@/types/catalog";

interface Props {
  brands: FacetValue[];
  categories?: { slug: string; name: string; count?: number; href: string }[];
  state: ReturnType<typeof useFilterParams>;
}

export function FilterSidebar({ brands, categories, state }: Props) {
  const { filters, update } = state;

  function applyPrice(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    update({ min_price: String(form.get("min_price")), max_price: String(form.get("max_price")) });
  }

  function toggleBrand(brand: string) {
    const selected = filters.brand.includes(brand)
      ? filters.brand.filter((b) => b !== brand)
      : [...filters.brand, brand];
    update({ brand: selected });
  }

  const active = filters.brand.length > 0 || filters.min_price || filters.max_price || filters.in_stock;

  return (
    <details open className="group rounded-lg border border-border p-4 md:border-0 md:p-0">
      <summary className="cursor-pointer font-semibold md:hidden">Filters</summary>
      <div className="mt-4 grid gap-6 md:mt-0">
        {categories && categories.length > 0 && (
          <section>
            <h2 className="mb-2 text-sm font-semibold">Category</h2>
            <ul className="grid gap-1 text-sm">
              {categories.map((c) => (
                <li key={c.slug}>
                  <Link to={c.href} className="hover:underline">
                    {c.name}
                    {c.count !== undefined && <span className="text-muted-foreground"> ({c.count})</span>}
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        )}

        <section>
          <h2 className="mb-2 text-sm font-semibold">Price (₹)</h2>
          {/* key resets the inputs when the URL changes, e.g. after "Clear all" */}
          <form key={`${filters.min_price}-${filters.max_price}`} onSubmit={applyPrice} className="grid gap-2">
            <div className="flex items-end gap-2">
              <div className="grid gap-1">
                <Label htmlFor="min_price" className="text-xs">Min</Label>
                <Input id="min_price" name="min_price" type="number" min={0} inputMode="numeric" defaultValue={filters.min_price} />
              </div>
              <div className="grid gap-1">
                <Label htmlFor="max_price" className="text-xs">Max</Label>
                <Input id="max_price" name="max_price" type="number" min={0} inputMode="numeric" defaultValue={filters.max_price} />
              </div>
            </div>
            <Button type="submit" variant="outline" size="sm">Apply price</Button>
          </form>
        </section>

        {brands.length > 0 && (
          <fieldset>
            <legend className="mb-2 text-sm font-semibold">Brand</legend>
            <div className="grid gap-1.5">
              {brands.map((b) => (
                <label key={b.value} className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={filters.brand.includes(b.value)}
                    onChange={() => toggleBrand(b.value)}
                    className="h-4 w-4 accent-brand"
                  />
                  {b.value} <span className="text-muted-foreground">({b.count})</span>
                </label>
              ))}
            </div>
          </fieldset>
        )}

        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={filters.in_stock}
            onChange={(e) => update({ in_stock: e.target.checked ? "1" : null })}
            className="h-4 w-4 accent-brand"
          />
          In stock only
        </label>

        {active && (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => update({ brand: null, min_price: null, max_price: null, in_stock: null })}
          >
            Clear all filters
          </Button>
        )}
      </div>
    </details>
  );
}

export function SortSelect({ value, onChange, withRelevance = false }: { value: string; onChange: (v: string) => void; withRelevance?: boolean }) {
  return (
    <label className="flex items-center gap-2 text-sm">
      Sort by
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="h-9 rounded-md border border-border bg-white px-2"
      >
        {withRelevance && <option value="">Best match</option>}
        <option value={withRelevance ? "newest" : ""}>Newest</option>
        <option value="price_asc">Price: low to high</option>
        <option value="price_desc">Price: high to low</option>
      </select>
    </label>
  );
}
