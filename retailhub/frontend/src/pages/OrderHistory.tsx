import { Link, useSearchParams } from "react-router";

import { errorMessage } from "@/api/client";
import { useOrders } from "@/api/orders";
import { FormError } from "@/components/layout/FormField";
import { StatusBadge } from "@/components/order/StatusBadge";
import { Button } from "@/components/ui/button";
import { formatINR, formatIST } from "@/lib/format";

const PAGE = 10;

export default function OrderHistory() {
  const [params, setParams] = useSearchParams();
  const offset = Math.max(0, Number(params.get("offset") ?? 0) || 0);
  const orders = useOrders(PAGE, offset);

  if (orders.isPending) return <p role="status" className="text-muted-foreground">Loading your orders…</p>;
  if (orders.isError) return <FormError message={errorMessage(orders.error)} />;
  const { items, total } = orders.data;

  return (
    <section>
      <h1 className="mb-6 text-2xl font-semibold">My orders</h1>
      {items.length === 0 ? (
        <div className="rounded-lg bg-muted p-8 text-center">
          <p>You have not placed any orders yet.</p>
          <Button asChild className="mt-4"><Link to="/products">Start shopping</Link></Button>
        </div>
      ) : (
        <ul className="grid gap-3">
          {items.map((o) => (
            <li key={o.order_number}>
              <Link
                to={`/orders/${o.order_number}`}
                className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border p-4 hover:border-brand"
              >
                <div>
                  <p className="font-medium">{o.order_number}</p>
                  <p className="text-sm text-muted-foreground">
                    {formatIST(o.created_at)} · {o.first_item}
                    {o.item_count > 1 && ` and more (${o.item_count} items)`}
                  </p>
                </div>
                <div className="flex items-center gap-3">
                  <StatusBadge status={o.status} />
                  <span className="font-semibold">{formatINR(o.total_amount)}</span>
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
