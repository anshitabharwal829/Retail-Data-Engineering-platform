import { PackageSearch } from "lucide-react";
import { useParams } from "react-router";

import { useCategories, useProducts } from "@/api/catalog";
import { errorMessage } from "@/api/client";
import { FormError } from "@/components/layout/FormField";
import { Breadcrumbs } from "@/components/product/Breadcrumbs";
import { FilterSidebar, SortSelect } from "@/components/product/FilterSidebar";
import { ProductGrid, ProductGridSkeleton } from "@/components/product/ProductGrid";
import { Button } from "@/components/ui/button";
import { useFilterParams } from "@/hooks/useFilterParams";
import type { CategoryNode, CategoryRef } from "@/types/catalog";
import NotFound from "./NotFound";

/** The path from a top-level category down to the one with this slug. */
function findPath(nodes: CategoryNode[], slug: string): CategoryNode[] | null {
  for (const node of nodes) {
    if (node.slug === slug) return [node];
    const below = findPath(node.children, slug);
    if (below) return [node, ...below];
  }
  return null;
}

export default function ProductList() {
  const { slug } = useParams();
  const state = useFilterParams();
  const { filters, update } = state;
  const categories = useCategories();
  const featured = state.params.get("featured") === "1";
  const onSale = state.params.get("on_sale") === "1";
  const products = useProducts({
    ...filters,
    category: slug,
    featured,
    on_sale: onSale,
    sort: filters.sort || undefined,
  });

  const path = slug && categories.data ? findPath(categories.data, slug) : null;
  if (slug && categories.data && !path) return <NotFound />;
  const current = path?.at(-1);
  const trail: CategoryRef[] = path?.slice(0, -1) ?? [];
  const items = products.data?.pages.flatMap((p) => p.items) ?? [];
  const brands = products.data?.pages[0]?.brands ?? [];
  const title = current?.name ?? (onSale ? "Deals" : featured ? "Featured" : "All products");
  const subcategories = (current ? current.children : categories.data) ?? [];

  return (
    <div>
      <Breadcrumbs trail={trail} current={title} />
      <div className="mb-8 flex flex-wrap items-end justify-between gap-4 border-b border-border pb-6">
        <div>
          <h1 className="text-3xl font-bold text-ink">{title}</h1>
          {current?.description && <p className="mt-1 text-muted-foreground">{current.description}</p>}
        </div>
        <SortSelect value={filters.sort} onChange={(sort) => update({ sort })} />
      </div>

      <div className="grid gap-8 md:grid-cols-[240px_1fr] lg:gap-10">
        <aside aria-label="Filters">
          <FilterSidebar
            brands={brands}
            state={state}
            categories={subcategories.map((c) => ({ slug: c.slug, name: c.name, href: `/category/${c.slug}` }))}
          />
        </aside>
        <section aria-live="polite" aria-busy={products.isFetching}>
          {products.isError && <FormError message={errorMessage(products.error)} />}
          {products.isPending ? (
            <ProductGridSkeleton className="lg:grid-cols-3" />
          ) : items.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-border bg-white p-12 text-center">
              <PackageSearch className="mx-auto size-10 text-slate-300" aria-hidden />
              <p className="mt-3 font-semibold">No products match these filters.</p>
              <p className="text-sm text-muted-foreground">Try removing a filter or widening the price range.</p>
            </div>
          ) : (
            <>
              <ProductGrid products={items} className="lg:grid-cols-3" />
              {products.hasNextPage && (
                <div className="mt-8 text-center">
                  <Button variant="outline" onClick={() => products.fetchNextPage()} disabled={products.isFetchingNextPage}>
                    {products.isFetchingNextPage ? "Loading…" : "Load more"}
                  </Button>
                </div>
              )}
            </>
          )}
        </section>
      </div>
    </div>
  );
}
