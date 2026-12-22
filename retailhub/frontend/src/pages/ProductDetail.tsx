import { Clock, RotateCcw, ShoppingCart, Truck, Wallet, Zap } from "lucide-react";
import { useState } from "react";
import { useNavigate, useParams } from "react-router";

import { useAddToCart } from "@/api/cart";
import { useProduct, useRelated } from "@/api/catalog";
import { errorMessage } from "@/api/client";
import { Breadcrumbs } from "@/components/product/Breadcrumbs";
import { ImageGallery } from "@/components/product/ImageGallery";
import { PriceTag } from "@/components/product/PriceTag";
import { ProductGrid } from "@/components/product/ProductGrid";
import { StockBadge } from "@/components/product/StockBadge";
import { VariantSelector } from "@/components/product/VariantSelector";
import { WishlistButton } from "@/components/engagement/WishlistButton";
import { ReviewsSection } from "@/components/review/ReviewsSection";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { QuantityStepper } from "@/components/ui/quantity-stepper";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { StarRating } from "@/components/ui/star-rating";
import { formatIST } from "@/lib/format";
import { choose, findVariant, initialSelection, type Selection } from "@/lib/variants";
import { useToasts } from "@/stores/toast";
import type { ProductDetail as Product } from "@/types/catalog";
import NotFound from "./NotFound";

const PROMISES = [
  { icon: Truck, title: "Free delivery", text: "on orders of ₹499+" },
  { icon: RotateCcw, title: "7-day returns", text: "after delivery" },
  { icon: Wallet, title: "Cash on delivery", text: "UPI, card, wallet too" },
];

function ProductSkeleton() {
  return (
    <LoadingRegion label="Loading product">
      <Skeleton className="mb-6 h-4 w-64" />
      <div className="grid gap-10 lg:grid-cols-2">
        <Skeleton className="aspect-square rounded-3xl" />
        <div className="space-y-4">
          <Skeleton className="h-3 w-24" />
          <Skeleton className="h-9 w-4/5" />
          <Skeleton className="h-4 w-full" />
          <Skeleton className="h-10 w-40" />
          <Skeleton className="h-10 w-72 rounded-full" />
          <Skeleton className="h-12 w-full rounded-xl" />
        </div>
      </div>
    </LoadingRegion>
  );
}

export default function ProductDetail() {
  const { slug = "" } = useParams();
  const product = useProduct(slug);

  if (product.isPending) return <ProductSkeleton />;
  if (product.isError || !product.data) return <NotFound />;
  // key: a new product starts with a fresh variant selection
  return <ProductView key={product.data.id} product={product.data} />;
}

function ProductView({ product }: { product: Product }) {
  const [selection, setSelection] = useState<Selection>(() => initialSelection(product.variants));
  const variant = findVariant(product.variants, selection) ?? product.variants[0];
  const related = useRelated(product.slug);
  const navigate = useNavigate();
  const addToCart = useAddToCart();
  const toast = useToasts((s) => s.show);
  const [quantity, setQuantity] = useState(1);
  const sellable = variant !== undefined && variant.stock_status !== "out_of_stock";
  const most = Math.min(10, variant?.stock_left ?? 10); // stock_left is only sent when stock is low
  const qty = Math.min(quantity, most);

  function add(thenCheckout: boolean) {
    if (!variant) return;
    addToCart.mutate(
      { variant_id: variant.id, quantity: qty },
      {
        onSuccess: () =>
          thenCheckout
            ? navigate("/checkout")
            : toast({
                title: "Added to your cart",
                description: `${qty} × ${product.name}${variant.name ? ` (${variant.name})` : ""}`,
                action: { label: "View cart", href: "/cart" },
              }),
      },
    );
  }
  const hasOptions = product.variants.some((v) => Object.keys(v.attributes).length > 0);
  const discount = variant
    ? Math.round((1 - Number(variant.price) / Number(variant.regular_price)) * 100)
    : product.discount_percent;

  return (
    <div>
      <Breadcrumbs trail={product.breadcrumbs} current={product.name} />
      <div className="grid gap-8 lg:grid-cols-2 lg:gap-12">
        <div className="lg:sticky lg:top-36 lg:self-start">
          <ImageGallery
            images={product.images}
            name={product.name}
            badge={discount > 0 ? <Badge tone="sale" className="bg-sale px-3 py-1 text-sm text-white shadow">{discount}% off</Badge> : undefined}
          />
        </div>

        <div className="grid content-start gap-6">
          <div>
            {product.brand && <p className="text-xs font-semibold uppercase tracking-widest text-brand">{product.brand}</p>}
            <h1 className="mt-2 text-3xl font-bold leading-tight text-ink sm:text-4xl">{product.name}</h1>
            {product.rating_count ? (
              <a href="#reviews" className="mt-2 inline-block rounded-lg hover:opacity-80">
                <StarRating average={product.rating_average} count={product.rating_count} className="text-sm" />
              </a>
            ) : null}
            {product.short_description && <p className="mt-3 text-base text-slate-600">{product.short_description}</p>}
          </div>

          <div aria-live="polite" className="rounded-2xl border border-border/70 bg-white p-5 shadow-card">
            <PriceTag
              price={variant?.price ?? product.price}
              regularPrice={variant?.regular_price ?? product.regular_price}
              discountPercent={discount}
              size="lg"
            />
            <p className="mt-1 text-xs text-muted-foreground">Inclusive of all taxes (18% GST)</p>
            {product.sale_ends_at && (
              <p className="mt-3 inline-flex items-center gap-1.5 rounded-lg bg-accent-soft px-2.5 py-1 text-sm font-medium text-sale">
                <Clock className="size-4" aria-hidden /> Sale ends {formatIST(product.sale_ends_at)} IST
              </p>
            )}
          </div>

          {hasOptions && (
            <VariantSelector
              variants={product.variants}
              selection={selection}
              onChoose={(name, value) => setSelection((s) => choose(product.variants, s, name, value))}
            />
          )}

          <div className="grid gap-4 border-t border-border pt-6">
            {variant ? <StockBadge status={variant.stock_status} left={variant.stock_left} /> : <StockBadge status="out_of_stock" />}
            <div className="flex flex-wrap items-center gap-3">
              {sellable && <QuantityStepper value={qty} max={most} onChange={setQuantity} />}
              <Button size="lg" className="flex-1 sm:flex-none" onClick={() => add(false)} disabled={!sellable || addToCart.isPending}>
                <ShoppingCart aria-hidden /> {addToCart.isPending ? "Adding…" : "Add to cart"}
              </Button>
              <Button size="lg" variant="accent" className="flex-1 sm:flex-none" onClick={() => add(true)} disabled={!sellable || addToCart.isPending}>
                <Zap aria-hidden /> Buy now
              </Button>
              <WishlistButton
                variantId={variant?.id}
                label={`${product.name}${variant && variant.name !== "Standard" ? ` (${variant.name})` : ""}`}
              />
            </div>
            {addToCart.isError && <p role="alert" className="text-sm text-danger">{errorMessage(addToCart.error)}</p>}
          </div>

          <ul className="grid grid-cols-3 gap-2 rounded-2xl bg-brand-50/70 p-3">
            {PROMISES.map(({ icon: Icon, title, text }) => (
              <li key={title} className="flex flex-col items-center gap-1 rounded-xl p-2 text-center">
                <Icon className="size-5 text-brand" aria-hidden />
                <span className="text-xs font-semibold text-ink">{title}</span>
                <span className="text-[11px] text-muted-foreground">{text}</span>
              </li>
            ))}
          </ul>

          <section className="border-t border-border pt-6">
            <h2 className="mb-3 text-lg font-semibold">About this product</h2>
            <p className="whitespace-pre-line leading-relaxed text-slate-700">{product.description ?? "No description yet."}</p>
            <dl className="mt-5 grid grid-cols-[auto_1fr] gap-x-8 gap-y-2 rounded-xl bg-muted/70 p-4 text-sm">
              <dt className="text-muted-foreground">SKU</dt>
              <dd className="font-mono text-xs leading-5">{variant?.sku ?? product.sku}</dd>
              {product.weight_grams && (
                <>
                  <dt className="text-muted-foreground">Weight</dt>
                  <dd>{product.weight_grams >= 1000 ? `${product.weight_grams / 1000} kg` : `${product.weight_grams} g`}</dd>
                </>
              )}
              <dt className="text-muted-foreground">Category</dt>
              <dd>{product.category.name}</dd>
            </dl>
          </section>
        </div>
      </div>

      <ReviewsSection slug={product.slug} />

      {related.data && related.data.length > 0 && (
        <section className="mt-20">
          <h2 className="mb-5 text-2xl font-bold">You may also like</h2>
          <ProductGrid products={related.data} />
        </section>
      )}
    </div>
  );
}
