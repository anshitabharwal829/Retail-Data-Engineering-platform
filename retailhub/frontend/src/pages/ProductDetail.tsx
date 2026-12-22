import { useState } from "react";
import { useParams } from "react-router";

import { useProduct, useRelated } from "@/api/catalog";
import { Breadcrumbs } from "@/components/product/Breadcrumbs";
import { ImageGallery } from "@/components/product/ImageGallery";
import { PriceTag } from "@/components/product/PriceTag";
import { ProductGrid } from "@/components/product/ProductGrid";
import { StockBadge } from "@/components/product/StockBadge";
import { VariantSelector } from "@/components/product/VariantSelector";
import { Button } from "@/components/ui/button";
import { formatIST } from "@/lib/format";
import { choose, findVariant, initialSelection, type Selection } from "@/lib/variants";
import type { ProductDetail as Product } from "@/types/catalog";
import NotFound from "./NotFound";

export default function ProductDetail() {
  const { slug = "" } = useParams();
  const product = useProduct(slug);

  if (product.isPending) return <p role="status" className="text-muted-foreground">Loading…</p>;
  if (product.isError || !product.data) return <NotFound />;
  // key: a new product starts with a fresh variant selection
  return <ProductView key={product.data.id} product={product.data} />;
}

function ProductView({ product }: { product: Product }) {
  const [selection, setSelection] = useState<Selection>(() => initialSelection(product.variants));
  const variant = findVariant(product.variants, selection) ?? product.variants[0];
  const related = useRelated(product.slug);
  const hasOptions = product.variants.some((v) => Object.keys(v.attributes).length > 0);
  const discount = variant
    ? Math.round((1 - Number(variant.price) / Number(variant.regular_price)) * 100)
    : product.discount_percent;

  return (
    <div>
      <Breadcrumbs trail={product.breadcrumbs} current={product.name} />
      <div className="grid gap-8 md:grid-cols-2">
        <ImageGallery images={product.images} name={product.name} />
        <div className="grid content-start gap-5">
          <div>
            {product.brand && <p className="text-sm uppercase tracking-wide text-muted-foreground">{product.brand}</p>}
            <h1 className="text-3xl font-semibold">{product.name}</h1>
            {product.short_description && <p className="mt-2 text-muted-foreground">{product.short_description}</p>}
          </div>

          <div aria-live="polite">
            <PriceTag
              price={variant?.price ?? product.price}
              regularPrice={variant?.regular_price ?? product.regular_price}
              discountPercent={discount}
              size="lg"
            />
            <p className="text-xs text-muted-foreground">Inclusive of all taxes</p>
            {product.sale_ends_at && (
              <p className="mt-1 text-sm text-green-700">Sale ends {formatIST(product.sale_ends_at)} IST</p>
            )}
          </div>

          {hasOptions && (
            <VariantSelector
              variants={product.variants}
              selection={selection}
              onChoose={(name, value) => setSelection((s) => choose(product.variants, s, name, value))}
            />
          )}

          {variant ? (
            <StockBadge status={variant.stock_status} left={variant.stock_left} />
          ) : (
            <StockBadge status="out_of_stock" />
          )}

          <div className="flex flex-wrap gap-3">
            <Button disabled aria-describedby="cart-note">Add to cart</Button>
            <Button variant="outline" disabled aria-describedby="cart-note">Buy now</Button>
          </div>
          <p id="cart-note" className="text-xs text-muted-foreground">The cart arrives in the next phase.</p>

          <section>
            <h2 className="mb-2 text-lg font-semibold">About this product</h2>
            <p className="whitespace-pre-line">{product.description ?? "No description yet."}</p>
            <dl className="mt-4 grid grid-cols-[auto_1fr] gap-x-6 gap-y-1 text-sm">
              <dt className="text-muted-foreground">SKU</dt>
              <dd>{variant?.sku ?? product.sku}</dd>
              {product.weight_grams && (
                <>
                  <dt className="text-muted-foreground">Weight</dt>
                  <dd>{product.weight_grams >= 1000 ? `${product.weight_grams / 1000} kg` : `${product.weight_grams} g`}</dd>
                </>
              )}
            </dl>
          </section>
        </div>
      </div>

      {related.data && related.data.length > 0 && (
        <section className="mt-12">
          <h2 className="mb-4 text-xl font-semibold">You may also like</h2>
          <ProductGrid products={related.data} />
        </section>
      )}
    </div>
  );
}
