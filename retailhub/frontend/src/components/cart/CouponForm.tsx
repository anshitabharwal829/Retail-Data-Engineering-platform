import { type FormEvent } from "react";

import { useApplyCoupon, useRemoveCoupon } from "@/api/cart";
import { errorMessage } from "@/api/client";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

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
        <div className="flex items-center justify-between rounded-md border border-dashed border-green-700 p-2">
          <span>
            Coupon <strong>{code}</strong> {problem ? "added" : "applied"}
          </span>
          <Button variant="ghost" size="sm" onClick={() => remove.mutate()} disabled={remove.isPending}>
            Remove
          </Button>
        </div>
        {problem && <p role="alert" className="text-danger">{problem}</p>}
      </div>
    );
  }

  return (
    <form onSubmit={onSubmit} className="grid gap-1">
      <label htmlFor="coupon" className="text-sm font-medium">Coupon code</label>
      <div className="flex gap-2">
        <Input id="coupon" name="coupon" autoComplete="off" className="uppercase" maxLength={40} />
        <Button type="submit" variant="outline" disabled={apply.isPending}>Apply</Button>
      </div>
      {apply.isError && <p role="alert" className="text-sm text-danger">{errorMessage(apply.error)}</p>}
    </form>
  );
}
