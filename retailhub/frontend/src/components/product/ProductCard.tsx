import { Link } from "react-router";

import { Badge } from "@/components/ui/badge";
import { StarRating } from "@/components/ui/star-rating";
import type { ProductSummary } from "@/types/catalog";

import { PriceTag } from "./PriceTag";

export function ProductCard({ product, onOpen }: { product: ProductSummary; onOpen?: (product: ProductSummary) => void }) {
  return (
    <article className="group relative flex h-full flex-col overflow-hidden rounded-2xl border border-border/70 bg-white shadow-card transition-all duration-200 ease-out hover:-translate-y-1 hover:border-brand-200 hover:shadow-lift">
      <div className="relative aspect-square overflow-hidden bg-muted">
        {product.image_url && (
          <img
            src={product.image_url}
            alt=""
            loading="lazy"
            className={`h-full w-full object-cover transition-transform duration-500 ease-out group-hover:scale-105 ${product.in_stock ? "" : "opacity-60 grayscale"}`}
          />
        )}
        <div className="absolute left-3 top-3 flex flex-col items-start gap-1.5">
          {product.discount_percent > 0 && (
            <Badge tone="sale" className="bg-sale text-white shadow-sm">{product.discount_percent}% off</Badge>
          )}
          {product.is_featured && <Badge tone="brand" className="bg-white/90 shadow-sm backdrop-blur">Featured</Badge>}
        </div>
        {!product.in_stock && (
          <Badge tone="dark" className="absolute bottom-3 left-3">Out of stock</Badge>
        )}
      </div>
      <div className="flex flex-1 flex-col p-4">
        {product.brand && (
          <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">{product.brand}</p>
        )}
        <h3 className="mt-1 line-clamp-2 text-sm font-medium leading-snug text-ink">
          {/* The link covers the whole card, so the card is one tab stop */}
          <Link
            to={`/product/${product.slug}`}
            onClick={onOpen && (() => onOpen(product))}
            className="after:absolute after:inset-0 focus-visible:outline-none"
          >
            {product.name}
          </Link>
        </h3>
        <StarRating average={product.rating_average} count={product.rating_count} className="mt-1.5" />
        <div className="mt-auto pt-3">
          <PriceTag price={product.price} regularPrice={product.regular_price} discountPercent={product.discount_percent} />
        </div>
      </div>
    </article>
  );
}
