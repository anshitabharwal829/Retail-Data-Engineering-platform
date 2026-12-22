import { ChevronRight, Package } from "lucide-react";
import { Link, useSearchParams } from "react-router";

import { errorMessage } from "@/api/client";
import { useOrders } from "@/api/orders";
import { FormError } from "@/components/layout/FormField";
import { StatusBadge } from "@/components/order/StatusBadge";
import { Button } from "@/components/ui/button";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { formatINR, formatIST } from "@/lib/format";

const PAGE = 10;

export default function OrderHistory() {
  const [params, setParams] = useSearchParams();
  const offset = Math.max(0, Number(params.get("offset") ?? 0) || 0);
  const orders = useOrders(PAGE, offset);

  if (orders.isPending)
    return (
      <LoadingRegion label="Loading your orders">
        <Skeleton className="mb-6 h-9 w-48" />
        <div className="grid gap-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-20 rounded-2xl" />)}</div>
      </LoadingRegion>
    );
  if (orders.isError) return <FormError message={errorMessage(orders.error)} />;
  const { items, total } = orders.data;

  return (
    <section>
      <h1 className="mb-6 text-3xl font-bold">My orders</h1>
      {items.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-border bg-white p-12 text-center">
          <Package className="mx-auto size-10 text-slate-300" aria-hidden />
          <p className="mt-3 font-medium">You have not placed any orders yet.</p>
          <Button asChild className="mt-4"><Link to="/products">Start shopping</Link></Button>
        </div>
      ) : (
        <ul className="grid gap-3">
          {items.map((o) => (
            <li key={o.order_number}>
              <Link
                to={`/orders/${o.order_number}`}
                className="group flex flex-wrap items-center gap-4 rounded-2xl border border-border/70 bg-white p-5 shadow-card transition-all hover:-translate-y-0.5 hover:border-brand-200 hover:shadow-lift"
              >
                <span aria-hidden className="grid size-11 place-items-center rounded-xl bg-brand-50 text-brand"><Package className="size-5" /></span>
                <div className="min-w-0 flex-1">
                  <p className="font-semibold text-ink">{o.order_number}</p>
                  <p className="text-sm text-muted-foreground">
                    {formatIST(o.created_at)} · {o.first_item}
                    {o.item_count > 1 && ` and more (${o.item_count} items)`}
                  </p>
                </div>
                <div className="flex items-center gap-3">
                  <StatusBadge status={o.status} />
                  <span className="font-bold tabular-nums">{formatINR(o.total_amount)}</span>
                  <ChevronRight className="size-5 text-slate-400 transition-transform group-hover:translate-x-1" aria-hidden />
                </div>
              </Link>
            </li>
          ))}
        </ul>
      )}
      {total > PAGE && (
        <nav aria-label="Pages" className="mt-6 flex items-center justify-center gap-3 text-sm">
          <Button variant="outline" size="sm" disabled={offset === 0} onClick={() => setParams({ offset: String(Math.max(0, offset - PAGE)) })}>Previous</Button>
          <span>{offset + 1}–{Math.min(offset + PAGE, total)} of {total}</span>
          <Button variant="outline" size="sm" disabled={offset + PAGE >= total} onClick={() => setParams({ offset: String(offset + PAGE) })}>Next</Button>
        </nav>
      )}
    </section>
  );
}
