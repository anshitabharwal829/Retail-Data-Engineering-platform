import { Heart, Trash2 } from "lucide-react";
import { Link } from "react-router";

import { useRemoveCartItem, useUpdateCartItem } from "@/api/cart";
import { errorMessage } from "@/api/client";
import { useSaveForLater } from "@/api/engagement";
import { Button } from "@/components/ui/button";
import { QuantityStepper } from "@/components/ui/quantity-stepper";
import { formatINR } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useAuth } from "@/stores/auth";
import type { CartItem } from "@/types/cart";

const MAX = 10;

export function CartLine({ item }: { item: CartItem }) {
  const update = useUpdateCartItem();
  const remove = useRemoveCartItem();
  const save = useSaveForLater();
  const signedIn = useAuth((s) => s.user !== null);
  const most = Math.min(MAX, item.stock_quantity);
  const priceChanged = item.unit_price !== item.price_when_added;
  const error = update.error ?? remove.error ?? save.error;

  return (
    <li className={cn("flex gap-4 p-4 sm:p-5", item.problem && "bg-red-50/60")}>
      <Link to={`/product/${item.product_slug}`} className="size-24 shrink-0 overflow-hidden rounded-xl bg-muted sm:size-28" tabIndex={-1} aria-hidden>
        {item.image_url && <img src={item.image_url} alt="" className="h-full w-full object-cover transition-transform hover:scale-105" />}
      </Link>
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <Link to={`/product/${item.product_slug}`} className="line-clamp-2 font-semibold text-ink hover:text-brand-700">{item.product_name}</Link>
            {item.variant_name !== "Standard" && <p className="text-sm text-muted-foreground">{item.variant_name}</p>}
          </div>
          <p className="shrink-0 text-base font-bold tabular-nums">{formatINR(item.line_total)}</p>
        </div>
        <p className="text-sm text-slate-600">
          {formatINR(item.unit_price)} each
          {priceChanged && (
            <span className="ml-2 text-xs font-medium text-warning">(was {formatINR(item.price_when_added)} when you added it)</span>
          )}
        </p>
        {item.problem && <p role="alert" className="text-sm font-medium text-danger">{item.problem}</p>}
        {error && <p role="alert" className="text-sm text-danger">{errorMessage(error)}</p>}
        <div className="mt-auto flex items-center gap-2 pt-2">
          <QuantityStepper
            size="sm"
            label={`Quantity of ${item.product_name}`}
            value={item.quantity}
            max={Math.max(most, 1)}
            onChange={(quantity) => update.mutate({ id: item.id, quantity })}
            disabled={update.isPending || item.stock_quantity === 0}
          />
          <Button variant="ghost" size="sm" className="text-slate-500 hover:bg-red-50 hover:text-danger" onClick={() => remove.mutate(item.id)} disabled={remove.isPending}>
            <Trash2 aria-hidden /> Remove
          </Button>
          {signedIn && (
            <Button variant="ghost" size="sm" className="text-slate-500 hover:bg-rose-50 hover:text-rose-600" onClick={() => save.mutate(item.id)} disabled={save.isPending}>
              <Heart aria-hidden /> Save for later
            </Button>
          )}
        </div>
      </div>
    </li>
  );
}
