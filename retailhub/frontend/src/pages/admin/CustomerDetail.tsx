import { ArrowLeft, Heart, LogIn, type LucideIcon, Package, RefreshCw, Star, UserPlus } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router";

import { useCustomer, useSetCustomerActive } from "@/api/admin";
import { errorMessage } from "@/api/client";
import { FormError } from "@/components/layout/FormField";
import { StatusBadge } from "@/components/order/StatusBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { Stars } from "@/components/ui/star-rating";
import { formatDateIST, formatINR, formatIST } from "@/lib/format";
import type { CustomerDetail as Customer } from "@/types/admin";
import type { OrderStatus } from "@/types/order";

const ACTIVITY_ICONS: Record<Customer["activity"][number]["kind"], LucideIcon> = {
  registered: UserPlus, login: LogIn, order: Package, status: RefreshCw, review: Star, wishlist: Heart,
};

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl bg-slate-50 p-3">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="mt-0.5 font-semibold tabular-nums">{value}</p>
    </div>
  );
}

function AccountSwitch({ customer }: { customer: Customer }) {
  const toggle = useSetCustomerActive(customer.id);
  const [confirming, setConfirming] = useState(false);

  if (!customer.is_active) {
    return <Button variant="outline" size="sm" onClick={() => toggle.mutate(true)} disabled={toggle.isPending}>Reactivate account</Button>;
  }
  if (!confirming) return <Button variant="outline" size="sm" onClick={() => setConfirming(true)}>Deactivate account</Button>;
  return (
    <div role="alertdialog" aria-label="Confirm deactivation" className="rounded-xl border border-red-200 bg-red-50 p-3 text-sm">
      <p>They will be signed out everywhere and cannot sign in until reactivated. Their orders and reviews stay.</p>
      <div className="mt-2 flex gap-2">
        <Button variant="danger" size="sm" disabled={toggle.isPending} onClick={() => toggle.mutate(false, { onSuccess: () => setConfirming(false) })}>Deactivate</Button>
        <Button variant="ghost" size="sm" onClick={() => setConfirming(false)}>Keep active</Button>
      </div>
      {toggle.isError && <FormError message={errorMessage(toggle.error)} />}
    </div>
  );
}

export default function AdminCustomerDetail() {
  const id = Number(useParams().customerId);
  const customer = useCustomer(id);

  if (customer.isError) return <FormError message={errorMessage(customer.error)} />;
  const c = customer.data;
  if (!c) return <LoadingRegion label="Loading the customer"><Skeleton className="h-96" /></LoadingRegion>;

  return (
    <section>
      <Link to="/admin/customers" className="mb-3 inline-flex items-center gap-1 text-sm font-medium text-slate-600 hover:text-brand"><ArrowLeft className="size-4" aria-hidden /> Customers</Link>
      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold">{c.first_name} {c.last_name}</h1>
          <p className="mt-1 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
            {c.email}{c.phone && ` · ${c.phone}`}
            <Badge tone={c.is_active ? "success" : "neutral"}>{c.is_active ? "Active" : "Deactivated"}</Badge>
            {c.is_verified && <Badge tone="brand">Email verified</Badge>}
          </p>
        </div>
        <AccountSwitch customer={c} />
      </div>

      <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
        <Fact label="Orders" value={String(c.orders)} />
        <Fact label="Total spent" value={formatINR(c.total_spent)} />
        <Fact label="Wallet" value={formatINR(c.wallet_balance)} />
        <Fact label="Addresses" value={String(c.addresses)} />
        <Fact label="Joined" value={formatDateIST(c.created_at)} />
        <Fact label="Last sign-in" value={c.last_login_at ? formatDateIST(c.last_login_at) : "Never"} />
      </div>

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-[1.4fr_1fr]">
        <div className="grid content-start gap-6">
          <section className="rounded-2xl border border-border/70 bg-white p-5 shadow-card">
            <h2 className="mb-3 font-semibold">Orders</h2>
            {c.orders_list.length === 0 ? <p className="text-sm text-muted-foreground">No orders yet.</p> : (
              <ul className="divide-y divide-border text-sm">
                {c.orders_list.map((o) => (
                  <li key={o.order_number} className="flex flex-wrap items-center gap-3 py-2.5">
                    <Link to={`/admin/orders/${o.order_number}`} className="font-semibold text-brand hover:text-brand-800">{o.order_number}</Link>
                    <span className="text-xs text-muted-foreground">{formatIST(o.created_at)}</span>
                    <span className="ml-auto"><StatusBadge status={o.status as OrderStatus} /></span>
                    <span className="w-24 text-right font-semibold tabular-nums">{formatINR(o.total_amount)}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>
          <section className="rounded-2xl border border-border/70 bg-white p-5 shadow-card">
            <h2 className="mb-3 font-semibold">Reviews</h2>
            {c.reviews.length === 0 ? <p className="text-sm text-muted-foreground">No reviews yet.</p> : (
              <ul className="grid gap-4 text-sm">
                {c.reviews.map((r) => (
                  <li key={r.id}>
                    <div className="flex flex-wrap items-center gap-2">
                      <Stars value={r.rating} />
                      <Link to={`/product/${r.product_slug}`} className="font-medium hover:text-brand">{r.product_name}</Link>
                      {!r.is_visible && <Badge>Hidden</Badge>}
                      <span className="ml-auto text-xs text-muted-foreground">{formatDateIST(r.created_at)}</span>
                    </div>
                    {r.title && <p className="mt-1 font-semibold">{r.title}</p>}
                    <p className="mt-0.5 text-slate-600">{r.body}</p>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>

        <section className="rounded-2xl border border-border/70 bg-white p-5 shadow-card">
          <h2 className="mb-3 font-semibold">Activity</h2>
          <ol className="relative grid gap-4 border-l border-border pl-5 text-sm">
            {c.activity.map((a, i) => {
              const Icon = ACTIVITY_ICONS[a.kind];
              return (
                <li key={`${a.at}-${i}`} className="relative">
                  <span className="absolute -left-[31px] grid size-5 place-items-center rounded-full bg-brand-50 text-brand ring-4 ring-white"><Icon className="size-3" aria-hidden /></span>
                  {a.link ? <Link to={a.link} className="hover:text-brand">{a.text}</Link> : <p>{a.text}</p>}
                  <p className="text-xs text-muted-foreground">{formatIST(a.at)}</p>
                </li>
              );
            })}
          </ol>
        </section>
      </div>
    </section>
  );
}
