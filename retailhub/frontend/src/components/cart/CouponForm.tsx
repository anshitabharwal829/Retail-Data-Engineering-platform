import { TicketPercent, X } from "lucide-react";
import { type FormEvent } from "react";

import { useApplyCoupon, useRemoveCoupon } from "@/api/cart";
import { errorMessage } from "@/api/client";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";

export function CouponForm({ code, problem }: { code: string | null; problem: string | null }) {
  const apply = useApplyCoupon();
  const remove = useRemoveCoupon();

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = String(new FormData(event.currentTarget).get("coupon")).trim();
    if (value) apply.mutate(value);
  }

  if (code) {
    return (
      <div className="grid gap-1 text-sm">
        <div className={cn("flex items-center gap-3 rounded-xl border border-dashed p-3", problem ? "border-amber-400 bg-amber-50" : "border-emerald-400 bg-success-soft/60")}>
          <TicketPercent className={cn("size-5", problem ? "text-warning" : "text-success")} aria-hidden />
          <span className="flex-1">
            Coupon <strong className="font-mono">{code}</strong> {problem ? "added" : "applied"}
          </span>
          <Button variant="ghost" size="sm" onClick={() => remove.mutate()} disabled={remove.isPending} aria-label={`Remove coupon ${code}`}>
            <X /> Remove
          </Button>
        </div>
        {problem && <p role="alert" className="text-danger">{problem}</p>}
      </div>
    );
  }

  return (
    <form onSubmit={onSubmit} className="grid gap-1.5">
      <label htmlFor="coupon" className="text-sm font-medium text-slate-700">Have a coupon?</label>
      <div className="flex gap-2">
        <Input id="coupon" name="coupon" autoComplete="off" placeholder="e.g. WELCOME10" className="font-mono uppercase placeholder:font-sans placeholder:normal-case" maxLength={40} />
        <Button type="submit" variant="soft" disabled={apply.isPending}>Apply</Button>
      </div>
      {apply.isError && <p role="alert" className="text-sm text-danger">{errorMessage(apply.error)}</p>}
    </form>
  );
}
