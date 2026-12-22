import { Heart, ShoppingCart, Trash2 } from "lucide-react";
import { Link } from "react-router";

import { errorMessage } from "@/api/client";
import { useMoveToCart, useRemoveFromWishlist, useWishlist } from "@/api/engagement";
import { FormError } from "@/components/layout/FormField";
import { PriceTag } from "@/components/product/PriceTag";
import { StockBadge } from "@/components/product/StockBadge";
import { Button } from "@/components/ui/button";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { formatDateIST } from "@/lib/format";
import { useToasts } from "@/stores/toast";
import type { WishlistItem } from "@/types/engagement";

function WishlistCard({ item }: { item: WishlistItem }) {
  const move = useMoveToCart();
  const remove = useRemoveFromWishlist();
  const toast = useToasts((s) => s.show);
  const soldOut = item.stock_status === "out_of_stock";
  return (
    <li className="flex flex-col overflow-hidden rounded-2xl border border-border/70 bg-white shadow-card transition-shadow hover:shadow-lift">
      <Link to={`/product/${item.product_slug}`} className="relative block aspect-[4/3] overflow-hidden bg-muted" tabIndex={-1} aria-hidden>
        {item.image_url && <img src={item.image_url} alt="" className={`h-full w-full object-cover transition-transform duration-500 hover:scale-105 ${soldOut ? "opacity-60 grayscale" : ""}`} />}
      </Link>
      <div className="flex flex-1 flex-col gap-1 p-4">
        {item.brand && <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">{item.brand}</p>}
        <Link to={`/product/${item.product_slug}`} className="line-clamp-2 font-semibold text-ink hover:text-brand-700">{item.product_name}</Link>
        {item.variant_name !== "Standard" && <p className="text-sm text-muted-foreground">{item.variant_name}</p>}
        <div className="mt-1"><PriceTag price={item.price} regularPrice={item.regular_price} discountPercent={item.discount_percent} /></div>
        <StockBadge status={item.stock_status} />
        <p className="text-xs text-muted-foreground">Saved {formatDateIST(item.added_at)}</p>
        {(move.error || remove.error) && <FormError message={errorMessage(move.error ?? remove.error)} />}
        <div className="mt-auto flex gap-2 pt-3">
          <Button
            size="sm"
            className="flex-1"
            disabled={soldOut || move.isPending}
            onClick={() => move.mutate(item.id, { onSuccess: () => toast({ title: "Moved to your cart", description: item.product_name, action: { label: "View cart", href: "/cart" } }) })}
          >
            <ShoppingCart aria-hidden /> {soldOut ? "Out of stock" : "Move to cart"}
          </Button>
          <Button
            size="sm"
            variant="ghost"
            className="text-slate-500 hover:bg-red-50 hover:text-danger"
            disabled={remove.isPending}
            onClick={() => remove.mutate(item.id)}
            aria-label={`Remove ${item.product_name} from wishlist`}
            title="Remove"
          >
            <Trash2 aria-hidden />
          </Button>
        </div>
      </div>
    </li>
  );
}

export default function Wishlist() {
  const wishlist = useWishlist();
  if (wishlist.isPending)
    return (
      <LoadingRegion label="Loading your wishlist">
        <Skeleton className="mb-6 h-9 w-48" />
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-80 rounded-2xl" />)}</div>
      </LoadingRegion>
    );
  if (wishlist.isError) return <FormError message={errorMessage(wishlist.error)} />;
  const items = wishlist.data;
  return (
    <section>
      <h1 className="mb-1 text-3xl font-bold">My wishlist</h1>
      <p className="mb-6 text-muted-foreground">{items.length} saved {items.length === 1 ? "item" : "items"}. We will tell you when a sold-out item is back.</p>
      {items.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-border bg-white p-12 text-center">
          <Heart className="mx-auto size-10 text-rose-300" aria-hidden />
          <p className="mt-3 font-semibold">Nothing saved yet</p>
          <p className="text-sm text-muted-foreground">Tap the heart on any product to keep it here.</p>
          <Button asChild className="mt-6"><Link to="/products">Browse products</Link></Button>
        </div>
      ) : (
        <ul className="grid grid-cols-2 gap-3 sm:gap-5 lg:grid-cols-4">
          {items.map((item) => <WishlistCard key={item.id} item={item} />)}
        </ul>
      )}
    </section>
  );
}
