import { ArrowRight, BadgePercent, RotateCcw, Truck } from "lucide-react";
import { Link } from "react-router";

import { useCategories, useProducts, useRecentlyViewed } from "@/api/catalog";
import { ProductGrid, ProductGridSkeleton } from "@/components/product/ProductGrid";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { categoryIcon, categoryTint } from "@/lib/category-icons";
import { cn } from "@/lib/utils";

function SectionHeading({ title, subtitle, href }: { title: string; subtitle?: string; href?: string }) {
  return (
    <div className="mb-5 flex items-end justify-between gap-4">
      <div>
        <h2 className="text-2xl font-bold text-ink">{title}</h2>
        {subtitle && <p className="mt-1 text-sm text-muted-foreground">{subtitle}</p>}
      </div>
      {href && (
        <Link to={href} className="group flex shrink-0 items-center gap-1 text-sm font-semibold text-brand hover:text-brand-800">
          See all <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" aria-hidden />
        </Link>
      )}
    </div>
  );
}

function Shelf({ title, subtitle, href, featured, onSale }: { title: string; subtitle: string; href: string; featured?: boolean; onSale?: boolean }) {
  const products = useProducts({ featured, on_sale: onSale, limit: 8 });
  const items = products.data?.pages[0]?.items ?? [];
  if (!products.isPending && items.length === 0) return null;
  return (
    <section className="mt-16">
      <SectionHeading title={title} subtitle={subtitle} href={href} />
      {products.isPending ? <ProductGridSkeleton count={4} /> : <ProductGrid products={items} />}
    </section>
  );
}

function RecentlyViewed() {
  const recent = useRecentlyViewed(4);
  const items = recent.data ?? [];
  if (items.length === 0) return null; // first visit: nothing to show, and no empty skeleton either
  return (
    <section className="mt-16">
      <SectionHeading title="Recently viewed" subtitle="Pick up where you left off" />
      <ProductGrid products={items} />
    </section>
  );
}

function Hero() {
  return (
    <section className="relative isolate overflow-hidden rounded-3xl bg-gradient-to-br from-brand-950 via-brand-800 to-brand-600 px-6 py-14 text-white shadow-pop sm:px-12 sm:py-20">
      {/* Decorative glow shapes */}
      <div aria-hidden className="absolute -right-24 -top-24 -z-10 size-96 rounded-full bg-accent/30 blur-3xl" />
      <div aria-hidden className="absolute -bottom-32 left-1/3 -z-10 size-96 rounded-full bg-fuchsia-500/25 blur-3xl" />
      <div aria-hidden className="absolute inset-0 -z-10 bg-[radial-gradient(circle_at_1px_1px,rgb(255_255_255/0.08)_1px,transparent_0)] [background-size:24px_24px]" />

      <div className="grid items-center gap-10 lg:grid-cols-[1.2fr_1fr]">
        <div>
          <p className="inline-flex items-center gap-2 rounded-full bg-white/10 px-3 py-1 text-xs font-semibold uppercase tracking-widest text-accent ring-1 ring-white/20 backdrop-blur">
            <BadgePercent className="size-4" aria-hidden /> Winter sale is live
          </p>
          <h1 className="mt-5 max-w-xl text-4xl font-extrabold leading-[1.1] sm:text-5xl lg:text-6xl">
            Deals across <span className="bg-gradient-to-r from-amber-200 to-accent bg-clip-text text-transparent">every category</span>
          </h1>
          <p className="mt-4 max-w-lg text-base text-indigo-100 sm:text-lg">
            Phones, books, kitchenware and more — priced in ₹, delivered free over ₹499.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Button asChild variant="accent" size="lg">
              <Link to="/products?on_sale=1">Shop the sale <ArrowRight aria-hidden /></Link>
            </Button>
            <Button asChild variant="outline" size="lg" className="border-white/30 bg-white/10 text-white backdrop-blur hover:border-white/60 hover:bg-white/20">
              <Link to="/products">Browse all</Link>
            </Button>
          </div>
        </div>
        <ul className="hidden gap-4 lg:grid" aria-label="Why shop with us">
          {[
            { icon: Truck, title: "Free delivery", text: "On every order of ₹499 or more" },
            { icon: RotateCcw, title: "Easy returns", text: "Changed your mind? 7 days to return" },
            { icon: BadgePercent, title: "Welcome offer", text: "WELCOME10 takes 10% off your first order" },
          ].map(({ icon: Icon, title, text }, i) => (
            <li
              key={title}
              className={cn(
                "flex items-center gap-4 rounded-2xl bg-white/10 p-4 ring-1 ring-white/15 backdrop-blur transition-transform hover:-translate-y-0.5",
                i === 1 && "ml-10",
              )}
            >
              <span className="grid size-11 place-items-center rounded-xl bg-accent text-accent-foreground">
                <Icon className="size-5" aria-hidden />
              </span>
              <span>
                <span className="block font-semibold">{title}</span>
                <span className="text-sm text-indigo-100">{text}</span>
              </span>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

export default function Home() {
  const categories = useCategories();
  return (
    <>
      <Hero />

      <section className="mt-16">
        <SectionHeading title="Shop by category" subtitle="Ten departments to explore" />
        <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 sm:gap-4 lg:grid-cols-5">
          {categories.data
            ? categories.data.map((c) => {
                const Icon = categoryIcon(c.slug);
                return (
                  <li key={c.slug}>
                    <Link
                      to={`/category/${c.slug}`}
                      className="group flex h-full flex-col rounded-2xl border border-border/70 bg-white p-5 shadow-card transition-all duration-200 hover:-translate-y-1 hover:border-brand-200 hover:shadow-lift"
                    >
                      <span className={cn("grid size-12 place-items-center rounded-xl transition-transform duration-200 group-hover:scale-110", categoryTint(c.slug))}>
                        <Icon className="size-6" aria-hidden />
                      </span>
                      <span className="mt-4 flex items-center gap-1 font-semibold text-ink">
                        {c.name}
                        <ArrowRight className="size-4 -translate-x-1 opacity-0 transition-all group-hover:translate-x-0 group-hover:opacity-100" aria-hidden />
                      </span>
                      {c.description && <span className="mt-1 line-clamp-2 text-xs text-muted-foreground">{c.description}</span>}
                    </Link>
                  </li>
                );
              })
            : Array.from({ length: 10 }, (_, i) => (
                <li key={i} aria-hidden className="rounded-2xl border border-border/70 bg-white p-5">
                  <Skeleton className="size-12 rounded-xl" />
                  <Skeleton className="mt-4 h-4 w-2/3" />
                  <Skeleton className="mt-2 h-3 w-full" />
                </li>
              ))}
        </ul>
      </section>

      <RecentlyViewed />
      <Shelf title="Featured picks" subtitle="Hand-picked favourites from every aisle" href="/products?featured=1" featured />

      <section className="mt-16 overflow-hidden rounded-3xl bg-gradient-to-r from-amber-100 via-orange-50 to-rose-100 p-8 sm:flex sm:items-center sm:justify-between sm:p-10">
        <div>
          <p className="text-sm font-semibold uppercase tracking-widest text-sale">New here?</p>
          <h2 className="mt-2 text-2xl font-bold text-ink sm:text-3xl">10% off your first order</h2>
          <p className="text-sm text-slate-600">Up to ₹200 off on orders of ₹499 or more.</p>
          <p className="mt-1 text-slate-700">Use code <span className="rounded-md bg-white px-2 py-0.5 font-mono font-bold text-brand-800 shadow-sm">WELCOME10</span> at checkout.</p>
        </div>
        <Button asChild size="lg" className="mt-6 sm:mt-0">
          <Link to="/products">Start shopping <ArrowRight aria-hidden /></Link>
        </Button>
      </section>

      <Shelf title="Today's deals" subtitle="Limited-time prices — while stocks last" href="/products?on_sale=1" onSale />
    </>
  );
}
