import { useRef } from "react";
import { PackageSearch } from "lucide-react";
import { Link } from "react-router";

import { useCategories, useSearch } from "@/api/catalog";
import { errorMessage } from "@/api/client";
import { FormError } from "@/components/layout/FormField";
import { FilterSidebar, SortSelect } from "@/components/product/FilterSidebar";
import { ProductGrid, ProductGridSkeleton } from "@/components/product/ProductGrid";
import { Button } from "@/components/ui/button";
import { useFilterParams } from "@/hooks/useFilterParams";
import { trackSearchClick } from "@/lib/tracking";
import type { CategoryNode } from "@/types/catalog";

const PAGE = 24;

function categoryNames(nodes: CategoryNode[] = [], into = new Map<string, string>()) {
  for (const n of nodes) {
    into.set(n.slug, n.name);
    categoryNames(n.children, into);
  }
  return into;
}

export default function Search() {
  const state = useFilterParams();
  const { params, filters, update } = state;
  const q = params.get("q") ?? "";
  const category = params.get("category") ?? undefined;
  const offset = Number(params.get("offset") ?? 0) || 0;
  const results = useSearch({ ...filters, q, category, sort: filters.sort || undefined, offset, limit: PAGE });
  const tree = useCategories().data;
  const names = categoryNames(tree);
  const topLevel = new Set(tree?.map((c) => c.slug));

  function pageHref(newOffset: number) {
    const next = new URLSearchParams(params);
    next.set("offset", String(newOffset));
    return `/search?${next}`;
  }

  function categoryHref(slug: string | null) {
    const next = new URLSearchParams(params);
    next.delete("offset");
    if (slug) next.set("category", slug);
    else next.delete("category");
    return `/search?${next}`;
  }

  const data = results.data;
  // Page 2+ is not logged again: its clicks belong to the first page's search
  const searchId = useRef<number | null>(null);
  if (data?.search_id) searchId.current = data.search_id;
  const total = data?.total ?? 0;

  return (
    <div>
      <div className="mb-8 flex flex-wrap items-end justify-between gap-4 border-b border-border pb-6">
        <div>
          <h1 className="text-3xl font-bold text-ink">{q ? `Results for “${q}”` : "Search"}</h1>
          {data && <p className="mt-1 text-muted-foreground">{total} {total === 1 ? "product" : "products"}</p>}
        </div>
        <SortSelect value={filters.sort} onChange={(sort) => update({ sort })} withRelevance />
      </div>
      <div className="grid gap-8 md:grid-cols-[240px_1fr] lg:gap-10">
        <aside aria-label="Filters">
          {category && (
            <p className="mb-4 text-sm">
              In {names.get(category) ?? category} ·{" "}
              <Link to={categoryHref(null)} className="text-brand hover:underline">all categories</Link>
            </p>
          )}
          <FilterSidebar
            brands={data?.brands ?? []}
            state={state}
            categories={
              category
                ? undefined
                : (data?.categories ?? [])
                    .filter((c) => topLevel.has(c.value))
                    .map((c) => ({ slug: c.value, name: names.get(c.value) ?? c.value, count: c.count, href: categoryHref(c.value) }))
            }
          />
        </aside>
        <section aria-live="polite" aria-busy={results.isFetching}>
          {results.isError && <FormError message={errorMessage(results.error)} />}
          {results.isPending ? (
            <ProductGridSkeleton className="lg:grid-cols-3" />
          ) : !data || data.items.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-border bg-white p-12 text-center">
              <PackageSearch className="mx-auto size-10 text-slate-300" aria-hidden />
              <p className="mt-3 font-semibold">No products found.</p>
              <p className="text-sm text-muted-foreground">Check the spelling, or try fewer filters.</p>
            </div>
          ) : (
            <>
              <ProductGrid
                products={data.items}
                className="lg:grid-cols-3"
                onOpen={(product) => trackSearchClick(searchId.current, product.id)}
              />
              <nav aria-label="Pages" className="mt-8 flex justify-center gap-3">
                {offset > 0 && (
                  <Button asChild variant="outline"><Link to={pageHref(Math.max(0, offset - PAGE))}>Previous</Link></Button>
                )}
                {offset + PAGE < total && (
                  <Button asChild variant="outline"><Link to={pageHref(offset + PAGE)}>Next</Link></Button>
                )}
              </nav>
            </>
          )}
        </section>
      </div>
    </div>
  );
}
