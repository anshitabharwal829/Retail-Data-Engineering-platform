import { Link } from "react-router";

import { useRemoveCartItem, useUpdateCartItem } from "@/api/cart";
import { errorMessage } from "@/api/client";
import { Button } from "@/components/ui/button";
import { formatINR } from "@/lib/format";
import type { CartItem } from "@/types/cart";

const MAX = 10;

export function CartLine({ item }: { item: CartItem }) {
  const update = useUpdateCartItem();
  const remove = useRemoveCartItem();
  const most = Math.max(item.quantity, Math.min(MAX, item.stock_quantity));
  const priceChanged = item.unit_price !== item.price_when_added;
  const error = update.error ?? remove.error;

  return (
    <li className="flex gap-4 py-4">
      <div className="h-24 w-24 shrink-0 overflow-hidden rounded-md bg-muted">
        {item.image_url && <img src={item.image_url} alt="" className="h-full w-full object-cover" />}
      </div>
      <div className="flex flex-1 flex-col gap-1">
        <Link to={`/product/${item.product_slug}`} className="font-medium hover:underline">{item.product_name}</Link>
        {item.variant_name !== "Standard" && <p className="text-sm text-muted-foreground">{item.variant_name}</p>}
        <p className="text-sm">
          {formatINR(item.unit_price)} each
          {priceChanged && (
            <span className="ml-2 text-xs text-amber-700">
              (was {formatINR(item.price_when_added)} when you added it)
            </span>
          )}
        </p>
        {item.problem && <p role="alert" className="text-sm font-medium text-danger">{item.problem}</p>}
        {error && <p role="alert" className="text-sm text-danger">{errorMessage(error)}</p>}
        <div className="mt-auto flex items-center gap-3">
          <label className="flex items-center gap-2 text-sm">
            Qty
            <select
              value={item.quantity}
              onChange={(e) => update.mutate({ id: item.id, quantity: Number(e.target.value) })}
              disabled={update.isPending || item.stock_quantity === 0}
              className="h-8 rounded-md border border-border bg-white px-2"
            >
              {Array.from({ length: most }, (_, i) => i + 1).map((n) => (
                <option key={n} value={n} disabled={n > item.stock_quantity}>{n}</option>
              ))}
            </select>
          </label>
          <Button variant="ghost" size="sm" onClick={() => remove.mutate(item.id)} disabled={remove.isPending}>
            Remove
          </Button>
        </div>
      </div>
      <p className="font-semibold">{formatINR(item.line_total)}</p>
    </li>
  );
}
