import { BadgeCheck, MessageSquareText } from "lucide-react";
import { Link } from "react-router";

import { errorMessage } from "@/api/client";
import { useMyReviews } from "@/api/engagement";
import { FormError } from "@/components/layout/FormField";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { Stars } from "@/components/ui/star-rating";
import { formatDateIST } from "@/lib/format";

export default function MyReviews() {
  const reviews = useMyReviews();
  if (reviews.isPending)
    return (
      <LoadingRegion label="Loading your reviews">
        <Skeleton className="mb-6 h-9 w-48" />
        <div className="space-y-3">{[0, 1].map((i) => <Skeleton key={i} className="h-32 rounded-2xl" />)}</div>
      </LoadingRegion>
    );
  if (reviews.isError) return <FormError message={errorMessage(reviews.error)} />;
  const items = reviews.data;
  return (
    <section className="mx-auto max-w-3xl">
      <h1 className="mb-6 text-3xl font-bold">My reviews</h1>
      {items.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-border bg-white p-12 text-center">
          <MessageSquareText className="mx-auto size-10 text-slate-300" aria-hidden />
          <p className="mt-3 font-semibold">You have not written any reviews</p>
          <p className="text-sm text-muted-foreground">Once an order is delivered, you can review what you bought.</p>
          <Button asChild variant="outline" className="mt-6"><Link to="/account/orders">See my orders</Link></Button>
        </div>
      ) : (
        <ul className="grid gap-3">
          {items.map((r) => (
            <li key={r.id} className="flex gap-4 rounded-2xl border border-border/70 bg-white p-5 shadow-card">
              <Link to={`/product/${r.product_slug}#reviews`} className="size-20 shrink-0 overflow-hidden rounded-xl bg-muted" tabIndex={-1} aria-hidden>
                {r.image_url && <img src={r.image_url} alt="" className="h-full w-full object-cover" />}
              </Link>
              <div className="min-w-0 flex-1">
                <Link to={`/product/${r.product_slug}#reviews`} className="font-semibold text-ink hover:text-brand-700">{r.product_name}</Link>
                <p className="mt-1 flex items-center gap-2">
                  <span className="flex" aria-hidden><Stars value={r.rating} className="size-4" /></span>
                  <span className="sr-only">{r.rating} out of 5 stars.</span>
                  <span className="text-xs text-muted-foreground">{formatDateIST(r.created_at)}</span>
                  {r.is_verified_purchase && <Badge tone="success" className="px-2 py-0"><BadgeCheck className="size-3.5" aria-hidden /> Verified</Badge>}
                </p>
                {r.title && <p className="mt-2 font-medium">{r.title}</p>}
                <p className="mt-1 line-clamp-3 text-sm text-slate-700">{r.body}</p>
                {r.helpful_count > 0 && <p className="mt-2 text-xs text-muted-foreground">{r.helpful_count} found this helpful</p>}
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
