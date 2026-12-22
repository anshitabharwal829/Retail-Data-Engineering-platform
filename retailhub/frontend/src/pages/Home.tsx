import { Link } from "react-router";

import { useCategories, useProducts } from "@/api/catalog";
import { ProductGrid, ProductGridSkeleton } from "@/components/product/ProductGrid";
import { Button } from "@/components/ui/button";

function Shelf({ title, href, featured, onSale }: { title: string; href: string; featured?: boolean; onSale?: boolean }) {
  const products = useProducts({ featured, on_sale: onSale, limit: 8 });
  const items = products.data?.pages[0]?.items ?? [];
  if (!products.isPending && items.length === 0) return null;
  return (
    <section className="mt-12">
      <div className="mb-4 flex items-baseline justify-between">
        <h2 className="text-xl font-semibold">{title}</h2>
        <Link to={href} className="text-sm text-brand hover:underline">See all</Link>
      </div>
      {products.isPending ? <ProductGridSkeleton count={4} /> : <ProductGrid products={items} />}
    </section>
  );
}

export default function Home() {
  const categories = useCategories();
  return (
    <>
      <section className="rounded-2xl bg-gradient-to-r from-brand to-indigo-400 px-8 py-14 text-white">
        <p className="text-sm font-medium uppercase tracking-widest opacity-90">Winter sale</p>
        <h1 className="mt-2 max-w-xl text-4xl font-bold">Deals across every category</h1>
        <p className="mt-3 max-w-lg opacity-90">Phones, books, kitchenware and more, priced in ₹.</p>
        <Button asChild className="mt-6 bg-white text-brand hover:bg-white/90">
          <Link to="/products?on_sale=1">Shop the sale</Link>
        </Button>
      </section>

      <section className="mt-12">
        <h2 className="mb-4 text-xl font-semibold">Shop by category</h2>
        <ul className="grid grid-cols-2 gap-3 sm:grid-cols-5">
          {categories.data?.map((c) => (
            <li key={c.slug}>
              <Link
                to={`/category/${c.slug}`}
                className="block rounded-lg border border-border p-4 hover:border-brand hover:bg-brand/5"
              >
                <span className="font-medium">{c.name}</span>
                {c.description && <span className="mt-1 block text-xs text-muted-foreground">{c.description}</span>}
              </Link>
            </li>
          ))}
        </ul>
      </section>

      <Shelf title="Featured" href="/products?featured=1" featured />
      <Shelf title="Deals" href="/products?on_sale=1" onSale />
    </>
  );
}
