import { Link } from "react-router";

import { useCart } from "@/api/cart";
import { errorMessage } from "@/api/client";
import { FormError } from "@/components/layout/FormField";
import { CartLine } from "@/components/cart/CartLine";
import { CouponForm } from "@/components/cart/CouponForm";
import { PriceSummary } from "@/components/cart/PriceSummary";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { useAuth } from "@/stores/auth";

export default function CartPage() {
  const cart = useCart();
  const user = useAuth((s) => s.user);

  if (cart.isPending) return <p role="status" className="text-muted-foreground">Loading your cart…</p>;
  if (cart.isError) return <FormError message={errorMessage(cart.error)} />;
  const data = cart.data;

  if (data.items.length === 0) {
    return (
      <section className="py-12 text-center">
        <h1 className="text-2xl font-semibold">Your cart is empty</h1>
        <Button asChild className="mt-6"><Link to="/products">Start shopping</Link></Button>
      </section>
    );
  }

  return (
    <div>
      <h1 className="mb-6 text-2xl font-semibold">Your cart ({data.item_count} {data.item_count === 1 ? "item" : "items"})</h1>
      <div className="grid gap-8 lg:grid-cols-[1fr_340px]">
        <ul className="divide-y divide-border">
          {data.items.map((item) => <CartLine key={item.id} item={item} />)}
        </ul>
        <Card className="grid content-start gap-5">
          <h2 className="text-lg font-semibold">Order summary</h2>
          <CouponForm code={data.coupon_code} problem={data.coupon_error} />
          <PriceSummary totals={data.totals} couponCode={data.coupon_error ? null : data.coupon_code} />
          {data.can_checkout ? (
            <Button asChild>
              <Link to={user ? "/checkout" : "/login?next=%2Fcheckout"}>{user ? "Checkout" : "Log in to check out"}</Link>
            </Button>
          ) : (
            <>
              <Button disabled>Checkout</Button>
              <p className="text-sm text-danger">Fix the highlighted items to continue.</p>
            </>
          )}
          {!user && <p className="text-xs text-muted-foreground">Your cart is saved and moves to your account when you log in.</p>}
        </Card>
      </div>
    </div>
  );
}
