import { isAxiosError } from "axios";
import { useState } from "react";
import { Link, Navigate, useNavigate } from "react-router";

import { useCart } from "@/api/cart";
import { errorMessage } from "@/api/client";
import { useAddresses, usePlaceOrder, useWallet } from "@/api/orders";
import { PriceSummary } from "@/components/cart/PriceSummary";
import { FormError } from "@/components/layout/FormField";
import { AddressForm, AddressText } from "@/components/order/AddressForm";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { formatINR } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { PaymentMethod } from "@/types/order";

const METHODS: { value: PaymentMethod; label: string; hint: string }[] = [
  { value: "cod", label: "Cash on delivery", hint: "Pay when your order arrives." },
  { value: "upi", label: "UPI", hint: "Demo: approves automatically after a short wait." },
  { value: "card_mock", label: "Card", hint: "Demo: use the test card 4111 1111 1111 1111." },
  { value: "wallet_mock", label: "RetailHub wallet", hint: "Pay from your prepaid balance." },
];

const newKey = () => crypto.randomUUID();

export default function Checkout() {
  const navigate = useNavigate();
  const cart = useCart();
  const addresses = useAddresses();
  const wallet = useWallet();
  const place = usePlaceOrder();
  const [chosenAddress, setChosenAddress] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);
  const [method, setMethod] = useState<PaymentMethod>("cod");
  const [card, setCard] = useState("");
  const [failure, setFailure] = useState<string | null>(null);
  // One key per attempt: a double click or retry cannot create a second order
  const [attemptKey, setAttemptKey] = useState(newKey);

  if (cart.isPending || addresses.isPending) return <p role="status" className="text-muted-foreground">Loading checkout…</p>;
  if (cart.isError) return <FormError message={errorMessage(cart.error)} />;
  if (cart.data.items.length === 0 && !place.isPending && !failure) return <Navigate to="/cart" replace />;

  const saved = addresses.data ?? [];
  const addressId = chosenAddress ?? saved.find((a) => a.is_default)?.id ?? saved[0]?.id ?? null;
  const showForm = adding || saved.length === 0;
  const totals = cart.data.totals;
  const balance = Number(wallet.data?.balance ?? 0);
  const walletShort = method === "wallet_mock" && balance < Number(totals.total);
  const ready = addressId !== null && cart.data.can_checkout && !walletShort && (method !== "card_mock" || card.replace(/\D/g, "").length >= 12);

  function submit() {
    if (addressId === null) return;
    setFailure(null);
    place.mutate(
      {
        key: attemptKey,
        input: {
          shipping_address_id: addressId,
          payment_method: method,
          card_number: method === "card_mock" ? card : undefined,
          expected_total: totals.total,
        },
      },
      {
        onSuccess: (order) => {
          if (order.payment_status === "failed") {
            setAttemptKey(newKey()); // that attempt is used up; the next one is new
            setFailure(`${order.history.at(-1)?.notes ?? "Payment failed"}. Nothing was charged and your items are back in your cart.`);
            return;
          }
          navigate(`/orders/${order.order_number}?placed=1`, { replace: true });
        },
        onError: (error) => {
          if (isAxiosError(error) && error.response?.status === 409) void cart.refetch();
        },
      },
    );
  }

  return (
    <div>
      <h1 className="mb-6 text-2xl font-semibold">Checkout</h1>
      <div className="grid gap-8 lg:grid-cols-[1fr_360px]">
        <div className="grid content-start gap-6">
          <Card>
            <h2 className="mb-4 text-lg font-semibold">1. Delivery address</h2>
            {showForm ? (
              <AddressForm
                onSaved={(a) => {
                  setChosenAddress(a.id);
                  setAdding(false);
                }}
                onCancel={saved.length ? () => setAdding(false) : undefined}
              />
            ) : (
              <fieldset className="grid gap-3">
                <legend className="sr-only">Choose an address</legend>
                {saved.map((a) => (
                  <label key={a.id} className={cn("flex gap-3 rounded-md border p-3", addressId === a.id ? "border-brand bg-brand/5" : "border-border")}>
                    <input type="radio" name="address" checked={addressId === a.id} onChange={() => setChosenAddress(a.id)} className="mt-1 accent-brand" />
                    <AddressText address={a} />
                  </label>
                ))}
                <Button variant="outline" size="sm" className="justify-self-start" onClick={() => setAdding(true)}>Add a new address</Button>
              </fieldset>
            )}
          </Card>

          <Card>
            <h2 className="mb-4 text-lg font-semibold">2. Payment</h2>
            <fieldset className="grid gap-3">
              <legend className="sr-only">Choose how to pay</legend>
              {METHODS.map((m) => (
                <label key={m.value} className={cn("grid gap-1 rounded-md border p-3", method === m.value ? "border-brand bg-brand/5" : "border-border")}>
                  <span className="flex items-center gap-3">
                    <input type="radio" name="method" value={m.value} checked={method === m.value} onChange={() => setMethod(m.value)} className="accent-brand" />
                    <span className="font-medium">{m.label}</span>
                    {m.value === "wallet_mock" && wallet.data && (
                      <span className="text-sm text-muted-foreground">Balance {formatINR(wallet.data.balance)}</span>
                    )}
                  </span>
                  <span className="pl-7 text-sm text-muted-foreground">{m.hint}</span>
                  {m.value === "card_mock" && method === "card_mock" && (
                    <span className="grid gap-1 pl-7">
                      <label htmlFor="card" className="text-sm font-medium">Card number</label>
                      <Input id="card" inputMode="numeric" autoComplete="off" value={card} onChange={(e) => setCard(e.target.value)} placeholder="4111 1111 1111 1111" maxLength={23} />
                    </span>
                  )}
                  {m.value === "wallet_mock" && walletShort && (
                    <span className="pl-7 text-sm text-danger">Not enough balance for this order.</span>
                  )}
                </label>
              ))}
            </fieldset>
          </Card>
        </div>

        <Card className="grid content-start gap-4">
          <h2 className="text-lg font-semibold">3. Review</h2>
          <ul className="grid gap-2 text-sm">
            {cart.data.items.map((i) => (
              <li key={i.id} className="flex justify-between gap-3">
                <span>{i.quantity} × {i.product_name}{i.variant_name !== "Standard" && ` (${i.variant_name})`}</span>
                <span>{formatINR(i.line_total)}</span>
              </li>
            ))}
          </ul>
          <PriceSummary totals={totals} couponCode={cart.data.coupon_code} />
          <div aria-live="assertive">
            {failure && <FormError message={failure} />}
            {place.isError && <FormError message={errorMessage(place.error)} />}
            {place.isPending && method === "upi" && (
              <p role="status" className="rounded-md bg-muted p-3 text-sm">Waiting for you to approve the payment in your UPI app…</p>
            )}
          </div>
          {!cart.data.can_checkout && (
            <p className="text-sm text-danger">Your cart needs attention. <Link to="/cart" className="underline">Review cart</Link></p>
          )}
          <Button onClick={submit} disabled={!ready || place.isPending}>
            {place.isPending ? "Placing order…" : `Place order · ${formatINR(totals.total)}`}
          </Button>
        </Card>
      </div>
    </div>
  );
}
