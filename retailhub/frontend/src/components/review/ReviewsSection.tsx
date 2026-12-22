import { BadgeCheck, MessageSquareText, PenLine, ThumbsUp } from "lucide-react";
import { useState } from "react";
import { Link, useLocation } from "react-router";

import { useHelpfulVote, useReviews } from "@/api/engagement";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Stars } from "@/components/ui/star-rating";
import { formatDateIST } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useAuth } from "@/stores/auth";
import type { Review, ReviewSort } from "@/types/engagement";

import { RatingBreakdown } from "./RatingBreakdown";
import { ReviewForm } from "./ReviewForm";

const PAGE = 5;

function ReviewCard({ review, slug, signedIn }: { review: Review; slug: string; signedIn: boolean }) {
  const vote = useHelpfulVote(slug);
  const edited = review.updated_at.slice(0, 19) !== review.created_at.slice(0, 19);
  return (
    <article className="border-b border-border py-5 last:border-0">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="flex" aria-hidden><Stars value={review.rating} className="size-4" /></span>
        <span className="sr-only">{review.rating} out of 5 stars.</span>
        {review.title && <h3 className="font-semibold text-ink">{review.title}</h3>}
      </div>
      <p className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <span className="font-medium text-slate-700">{review.author}</span>
        <span aria-hidden>·</span>
        <span>{formatDateIST(review.created_at)}{edited && " (edited)"}</span>
        {review.is_verified_purchase && (
          <Badge tone="success" className="px-2 py-0"><BadgeCheck className="size-3.5" aria-hidden /> Verified purchase</Badge>
        )}
        {review.is_mine && <Badge tone="brand" className="px-2 py-0">Your review</Badge>}
      </p>
      <p className="mt-3 whitespace-pre-line leading-relaxed text-slate-700">{review.body}</p>
      <div className="mt-3 flex items-center gap-3 text-xs text-muted-foreground">
        {signedIn && !review.is_mine ? (
          <Button
            variant="outline"
            size="sm"
            className={cn("h-8 text-xs", review.voted_helpful && "border-brand-200 bg-brand-50 text-brand-800")}
            disabled={review.voted_helpful || vote.isPending}
            aria-pressed={review.voted_helpful}
            onClick={() => vote.mutate(review.id)}
          >
            <ThumbsUp aria-hidden /> Helpful{review.helpful_count > 0 && ` (${review.helpful_count})`}
          </Button>
        ) : (
          review.helpful_count > 0 && (
            <span>{review.helpful_count} {review.helpful_count === 1 ? "person" : "people"} found this helpful</span>
          )
        )}
      </div>
    </article>
  );
}

export function ReviewsSection({ slug }: { slug: string }) {
  const user = useAuth((s) => s.user);
  const location = useLocation();
  const [sort, setSort] = useState<ReviewSort>("recent");
  const [rating, setRating] = useState<number | null>(null);
  const [limit, setLimit] = useState(PAGE);
  const [writing, setWriting] = useState(false);
  const reviews = useReviews(slug, { sort, rating, limit });
  const data = reviews.data;
  const viewer = data?.viewer;

  return (
    <section id="reviews" aria-labelledby="reviews-heading" className="mt-20 scroll-mt-40">
      <h2 id="reviews-heading" className="mb-6 text-2xl font-bold">Ratings & reviews</h2>
      {!data ? (
        <div className="grid gap-8 lg:grid-cols-[320px_1fr]" aria-hidden>
          <Skeleton className="h-56 rounded-2xl" />
          <div className="space-y-3"><Skeleton className="h-24 rounded-xl" /><Skeleton className="h-24 rounded-xl" /></div>
        </div>
      ) : (
        <div className="grid items-start gap-8 lg:grid-cols-[320px_1fr]">
          <div className="grid gap-6 rounded-2xl border border-border/70 bg-white p-6 shadow-card lg:sticky lg:top-36">
            <RatingBreakdown
              summary={data.summary}
              active={rating}
              onPick={(stars) => {
                setRating(stars);
                setLimit(PAGE);
              }}
            />
            <div className="border-t border-border pt-5 text-sm">
              {!user ? (
                <p className="text-muted-foreground">
                  Bought this?{" "}
                  <Link to={`/login?next=${encodeURIComponent(location.pathname + "#reviews")}`} className="font-semibold text-brand hover:text-brand-800">
                    Log in to review it
                  </Link>
                </p>
              ) : viewer?.can_review || viewer?.my_review ? (
                <Button variant={viewer.my_review ? "outline" : "default"} className="w-full" onClick={() => setWriting(true)} disabled={writing}>
                  <PenLine aria-hidden /> {viewer.my_review ? "Edit your review" : "Write a review"}
                </Button>
              ) : (
                <p className="text-muted-foreground">{viewer?.reason}</p>
              )}
            </div>
          </div>

          <div className="min-w-0 rounded-2xl border border-border/70 bg-white px-6 shadow-card">
            {writing && (
              <div className="pt-6">
                <ReviewForm slug={slug} existing={viewer?.my_review} onDone={() => setWriting(false)} />
              </div>
            )}
            {data.summary.count > 0 && (
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border py-4">
                <p className="text-sm text-muted-foreground" aria-live="polite">
                  {rating ? `${data.total} ${rating}-star ${data.total === 1 ? "review" : "reviews"}` : `${data.total} ${data.total === 1 ? "review" : "reviews"}`}
                </p>
                <label className="flex items-center gap-2 text-sm font-medium text-slate-600">
                  Sort by
                  <Select value={sort} onChange={(e) => { setSort(e.target.value as ReviewSort); setLimit(PAGE); }} className="h-9 w-auto">
                    <option value="recent">Most recent</option>
                    <option value="helpful">Most helpful</option>
                    <option value="highest">Highest rating</option>
                    <option value="lowest">Lowest rating</option>
                  </Select>
                </label>
              </div>
            )}
            {data.items.length === 0 ? (
              <div className="py-12 text-center">
                <MessageSquareText className="mx-auto size-10 text-slate-300" aria-hidden />
                <p className="mt-3 font-semibold">No reviews yet</p>
                <p className="text-sm text-muted-foreground">Reviews come from customers who received this product.</p>
              </div>
            ) : (
              <div className={cn(reviews.isFetching && "opacity-70 transition-opacity")}>
                {data.items.map((r) => <ReviewCard key={r.id} review={r} slug={slug} signedIn={user !== null} />)}
              </div>
            )}
            {data.items.length < data.total && (
              <div className="border-t border-border py-4 text-center">
                <Button variant="soft" onClick={() => setLimit((n) => n + PAGE)} disabled={reviews.isFetching}>
                  Show more reviews
                </Button>
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
