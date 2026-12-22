import { type FormEvent, useState } from "react";

import { errorMessage } from "@/api/client";
import { useEditReview, useWriteReview } from "@/api/engagement";
import { FormError } from "@/components/layout/FormField";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { Review } from "@/types/engagement";

import { StarInput } from "./StarInput";

interface Props {
  slug: string;
  existing?: Review | null;
  onDone: () => void;
}

export function ReviewForm({ slug, existing, onDone }: Props) {
  const write = useWriteReview(slug);
  const edit = useEditReview(slug);
  const [rating, setRating] = useState(existing?.rating ?? 0);
  const [problem, setProblem] = useState<string | null>(null);
  const action = existing ? edit : write;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const body = String(form.get("body") ?? "").trim();
    if (!rating) return setProblem("Choose a star rating.");
    if (body.length < 10) return setProblem("Write at least 10 characters about the product.");
    setProblem(null);
    const input = { rating, title: String(form.get("title") ?? "").trim() || null, body };
    if (existing) edit.mutate({ id: existing.id, input }, { onSuccess: onDone });
    else write.mutate(input, { onSuccess: onDone });
  }

  return (
    <form noValidate onSubmit={submit} aria-label={existing ? "Edit your review" : "Write a review"} className="grid gap-4 rounded-2xl border border-brand-100 bg-brand-50/40 p-5">
      <StarInput value={rating} onChange={setRating} />
      <div className="grid gap-1.5">
        <label htmlFor="review-title" className="text-sm font-medium text-slate-700">Title (optional)</label>
        <Input id="review-title" name="title" maxLength={120} defaultValue={existing?.title ?? ""} placeholder="Sum it up in a few words" />
      </div>
      <div className="grid gap-1.5">
        <label htmlFor="review-body" className="text-sm font-medium text-slate-700">Your review</label>
        <textarea
          id="review-body"
          name="body"
          required
          minLength={10}
          maxLength={2000}
          rows={4}
          defaultValue={existing?.body ?? ""}
          placeholder="What did you like or dislike? How did you use it?"
          className="w-full rounded-xl border border-border bg-white px-3.5 py-2.5 text-sm shadow-sm placeholder:text-slate-400 focus-visible:border-brand-500 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-brand-100"
        />
      </div>
      <FormError message={problem ?? (action.isError ? errorMessage(action.error) : null)} />
      <div className="flex gap-2">
        <Button type="submit" disabled={action.isPending}>
          {action.isPending ? "Saving…" : existing ? "Save changes" : "Post review"}
        </Button>
        <Button type="button" variant="ghost" onClick={onDone}>Cancel</Button>
      </div>
    </form>
  );
}
