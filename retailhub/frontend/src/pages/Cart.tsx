import { ArrowRight, Lock, ShoppingBag } from "lucide-react";
import { Link } from "react-router";

import { useCart } from "@/api/cart";
import { errorMessage } from "@/api/client";
import { CartLine } from "@/components/cart/CartLine";
import { CheckoutSteps } from "@/components/cart/CheckoutSteps";
import { CouponForm } from "@/components/cart/CouponForm";
import { PriceSummary } from "@/components/cart/PriceSummary";
import { FormError } from "@/components/layout/FormField";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { useAuth } from "@/stores/auth";

function CartSkeleton() {
  return (
    <LoadingRegion label="Loading your cart">
      <Skeleton className="mb-8 h-8 w-full max-w-xl" />
      <div className="grid gap-8 lg:grid-cols-[1fr_380px]">
        <div className="space-y-3">
          {[0, 1].map((i) => <Skeleton key={i} className="h-36 rounded-2xl" />)}
        </div>
        <Skeleton className="h-80 rounded-2xl" />
      </div>
    </LoadingRegion>
  );
}

export default function CartPage() {
  const cart = useCart();
  const user = useAuth((s) => s.user);

  if (cart.isPending) return <CartSkeleton />;
  if (cart.isError) return <FormError message={errorMessage(cart.error)} />;
  const data = cart.data;

  if (data.items.length === 0) {
    return (
      <section className="mx-auto max-w-md py-16 text-center">
        <span className="mx-auto grid size-20 place-items-center rounded-full bg-brand-50 text-brand">
          <ShoppingBag className="size-9" aria-hidden />
        </span>
        <h1 className="mt-6 text-2xl font-bold">Your cart is empty</h1>
        <p className="mt-2 text-muted-foreground">Find something you love — free delivery on orders of ₹499 or more.</p>
        <Button asChild size="lg" className="mt-8"><Link to="/products">Start shopping <ArrowRight aria-hidden /></Link></Button>
      </section>
    );
  }

  return (
    <div>
      <CheckoutSteps current="Cart" />
      <h1 className="mb-6 text-3xl font-bold">Your cart ({data.item_count} {data.item_count === 1 ? "item" : "items"})</h1>
      <div className="grid items-start gap-8 lg:grid-cols-[1fr_380px]">
        <ul className="divide-y divide-border overflow-hidden rounded-2xl border border-border/70 bg-white shadow-card">
          {data.items.map((item) => <CartLine key={item.id} item={item} />)}
        </ul>
        <Card className="grid gap-5 lg:sticky lg:top-36">
          <h2 className="text-lg font-bold">Order summary</h2>
          <CouponForm code={data.coupon_code} problem={data.coupon_error} />
          <PriceSummary totals={data.totals} couponCode={data.coupon_error ? null : data.coupon_code} />
          {data.can_checkout ? (
            <Button asChild size="lg">
              <Link to={user ? "/checkout" : "/login?next=%2Fcheckout"}>
                {user ? "Checkout" : "Log in to check out"}
              </Link>
            </Button>
          ) : (
            <>
              <Button size="lg" disabled>Checkout</Button>
              <p className="text-sm text-danger">Fix the highlighted items to continue.</p>
            </>
          )}
          <p className="flex items-center justify-center gap-1.5 text-xs text-muted-foreground">
            <Lock className="size-3.5" aria-hidden /> Secure checkout · COD, UPI, card or wallet
          </p>
          {!user && <p className="text-center text-xs text-muted-foreground">Your cart is saved and moves to your account when you log in.</p>}
        </Card>
      </div>
    </div>
  );
}
