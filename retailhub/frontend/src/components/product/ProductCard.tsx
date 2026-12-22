import { Link } from "react-router";

import type { ProductSummary } from "@/types/catalog";

import { PriceTag } from "./PriceTag";

export function ProductCard({ product }: { product: ProductSummary }) {
  return (
    <article className="group relative flex flex-col rounded-lg border border-border bg-white p-3 transition-shadow hover:shadow-md">
      <div className="relative aspect-square overflow-hidden rounded-md bg-muted">
        {product.image_url && (
          <img
            src={product.image_url}
            alt=""
            loading="lazy"
            className="h-full w-full object-cover transition-transform group-hover:scale-105"
          />
        )}
        {product.discount_percent > 0 && (
          <span className="absolute left-2 top-2 rounded bg-green-700 px-2 py-0.5 text-xs font-semibold text-white">
            {product.discount_percent}% off
          </span>
        )}
        {!product.in_stock && (
          <span className="absolute inset-x-0 bottom-0 bg-black/60 py-1 text-center text-xs font-medium text-white">
            Out of stock
          </span>
        )}
      </div>
      <p className="mt-3 text-xs uppercase tracking-wide text-muted-foreground">{product.brand}</p>
      <h3 className="line-clamp-2 text-sm font-medium">
        {/* The link covers the whole card, so the card is one tab stop */}
        <Link to={`/product/${product.slug}`} className="after:absolute after:inset-0 focus-visible:outline-none">
          {product.name}
        </Link>
      </h3>
      <div className="mt-auto pt-2">
        <PriceTag
          price={product.price}
          regularPrice={product.regular_price}
          discountPercent={product.discount_percent}
        />
      </div>
    </article>
  );
}
