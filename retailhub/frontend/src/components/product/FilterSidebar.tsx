import { SlidersHorizontal } from "lucide-react";
import { type FormEvent } from "react";
import { Link } from "react-router";

import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import type { useFilterParams } from "@/hooks/useFilterParams";
import type { FacetValue } from "@/types/catalog";
import { Stars } from "@/components/ui/star-rating";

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

  const active = filters.brand.length > 0 || filters.min_price || filters.max_price || filters.in_stock || filters.min_rating;

  return (
    <details open className="group rounded-2xl border border-border/70 bg-white p-5 shadow-card md:sticky md:top-36">
      <summary className="flex cursor-pointer items-center gap-2 font-semibold md:pointer-events-none md:mb-1 md:list-none">
        <SlidersHorizontal className="size-4 text-brand" aria-hidden /> Filters
      </summary>
      <div className="mt-4 grid divide-y divide-border [&>*]:py-5 [&>*:first-child]:pt-0 [&>*:last-child]:pb-0">
        {categories && categories.length > 0 && (
          <section>
            <h2 className="mb-3 text-xs font-bold uppercase tracking-wider text-slate-500">Category</h2>
            <ul className="grid gap-1 text-sm">
              {categories.map((c) => (
                <li key={c.slug}>
                  <Link to={c.href} className="flex justify-between rounded-lg px-2 py-1.5 -mx-2 text-slate-700 transition-colors hover:bg-brand-50 hover:text-brand-800">
                    {c.name}
                    {c.count !== undefined && <span className="text-xs text-muted-foreground"> ({c.count})</span>}
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        )}

        <section>
          <h2 className="mb-3 text-xs font-bold uppercase tracking-wider text-slate-500">Price (₹)</h2>
          {/* key resets the inputs when the URL changes, e.g. after "Clear all" */}
          <form key={`${filters.min_price}-${filters.max_price}`} onSubmit={applyPrice} className="grid gap-2">
            <div className="flex items-end gap-2">
              <div className="grid gap-1">
                <Label htmlFor="min_price" className="text-xs">Min</Label>
                <Input className="h-10" id="min_price" name="min_price" type="number" min={0} inputMode="numeric" defaultValue={filters.min_price} />
              </div>
              <div className="grid gap-1">
                <Label htmlFor="max_price" className="text-xs">Max</Label>
                <Input className="h-10" id="max_price" name="max_price" type="number" min={0} inputMode="numeric" defaultValue={filters.max_price} />
              </div>
            </div>
            <Button type="submit" variant="outline" size="sm">Apply price</Button>
          </form>
        </section>

        {brands.length > 0 && (
          <fieldset>
            <legend className="mb-3 text-xs font-bold uppercase tracking-wider text-slate-500">Brand</legend>
            <div className="grid gap-1.5">
              {brands.map((b) => (
                <label key={b.value} className="flex cursor-pointer items-center gap-2.5 text-sm text-slate-700 hover:text-ink">
                  <input
                    type="checkbox"
                    checked={filters.brand.includes(b.value)}
                    onChange={() => toggleBrand(b.value)}
                    className="size-4 rounded accent-brand"
                  />
                  <span className="flex-1">{b.value}</span> <span className="text-xs text-muted-foreground">({b.count})</span>
                </label>
              ))}
            </div>
          </fieldset>
        )}

        <fieldset>
          <legend className="mb-3 text-xs font-bold uppercase tracking-wider text-slate-500">Customer rating</legend>
          <div className="grid gap-1.5">
            {[4, 3].map((stars) => (
              <label key={stars} className="flex cursor-pointer items-center gap-2.5 text-sm text-slate-700 hover:text-ink">
                <input
                  type="radio"
                  name="min_rating"
                  checked={filters.min_rating === String(stars)}
                  onChange={() => update({ min_rating: String(stars) })}
                  className="size-4 accent-brand"
                />
                <span className="flex" aria-hidden><Stars value={stars} className="size-3.5" /></span>
                <span>{stars}★ & up</span>
              </label>
            ))}
          </div>
        </fieldset>

        <label className="flex cursor-pointer items-center gap-2.5 text-sm font-medium">
          <input
            type="checkbox"
            checked={filters.in_stock}
            onChange={(e) => update({ in_stock: e.target.checked ? "1" : null })}
            className="size-4 rounded accent-brand"
          />
          In stock only
        </label>

        {active && (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => update({ brand: null, min_price: null, max_price: null, in_stock: null, min_rating: null })}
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
    <label className="flex items-center gap-2 text-sm font-medium text-slate-600">
      Sort by
      <Select value={value} onChange={(e) => onChange(e.target.value)} className="h-10 w-auto">
        {withRelevance && <option value="">Best match</option>}
        <option value={withRelevance ? "newest" : ""}>Newest</option>
        <option value="price_asc">Price: low to high</option>
        <option value="price_desc">Price: high to low</option>
        <option value="rating">Top rated</option>
      </Select>
    </label>
  );
}
