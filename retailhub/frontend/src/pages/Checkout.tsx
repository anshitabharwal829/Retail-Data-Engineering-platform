import { isAxiosError } from "axios";
import { Banknote, Check, CreditCard, Lock, MapPin, Smartphone, Wallet, type LucideIcon } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link, Navigate, useNavigate } from "react-router";

import { useCart } from "@/api/cart";
import { errorMessage } from "@/api/client";
import { useAddresses, usePlaceOrder, useWallet } from "@/api/orders";
import { CheckoutSteps } from "@/components/cart/CheckoutSteps";
import { PriceSummary } from "@/components/cart/PriceSummary";
import { FieldError, FormError } from "@/components/layout/FormField";
import { AddressForm, AddressText } from "@/components/order/AddressForm";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { formatINR } from "@/lib/format";
import { cn } from "@/lib/utils";
import { cardNumberSchema, check } from "@/lib/validation";
import type { Address, PaymentMethod } from "@/types/order";

const METHODS: { value: PaymentMethod; label: string; hint: string; icon: LucideIcon }[] = [
  { value: "cod", label: "Cash on delivery", hint: "Pay when your order arrives.", icon: Banknote },
  { value: "upi", label: "UPI", hint: "Demo: approves automatically after a short wait.", icon: Smartphone },
  { value: "card_mock", label: "Card", hint: "Demo: use the test card 4111 1111 1111 1111.", icon: CreditCard },
  { value: "wallet_mock", label: "RetailHub wallet", hint: "Pay from your prepaid balance.", icon: Wallet },
];

const newKey = () => crypto.randomUUID();

/** One section of the checkout: open while it is the current step, a one-line summary once done. */
function StepPanel({ n, title, done, open, summary, onChange, children }: {
  n: number; title: string; done: boolean; open: boolean; summary?: ReactNode; onChange?: () => void; children: ReactNode;
}) {
  return (
    <section aria-labelledby={`step-${n}`} className={cn("rounded-2xl border bg-white shadow-card transition-shadow", open ? "border-brand-200 ring-4 ring-brand-50" : "border-border/70")}>
      <header className="flex items-center gap-3 p-5">
        <span className={cn("grid size-8 shrink-0 place-items-center rounded-full text-sm font-bold", done ? "bg-success text-white" : open ? "bg-brand text-white" : "bg-muted text-slate-400")}>
          {done ? <Check className="size-4" aria-hidden /> : n}
        </span>
        <h2 id={`step-${n}`} className={cn("flex-1 text-lg font-bold", !open && !done && "text-slate-400")}>{title}</h2>
        {done && !open && onChange && <Button variant="soft" size="sm" onClick={onChange}>Change</Button>}
      </header>
      {open ? <div className="border-t border-border px-5 pb-5 pt-4">{children}</div> : done && summary && <div className="-mt-2 px-5 pb-5 pl-16 text-sm text-slate-600">{summary}</div>}
    </section>
  );
}

function CheckoutSkeleton() {
  return (
    <LoadingRegion label="Loading checkout">
      <Skeleton className="mb-8 h-8 w-full max-w-xl" />
      <div className="grid gap-8 lg:grid-cols-[1fr_400px]">
        <div className="space-y-4"><Skeleton className="h-40 rounded-2xl" /><Skeleton className="h-64 rounded-2xl" /></div>
        <Skeleton className="h-96 rounded-2xl" />
      </div>
    </LoadingRegion>
  );
}

export default function Checkout() {
  const navigate = useNavigate();
  const cart = useCart();
  const addresses = useAddresses();
  const wallet = useWallet();
  const place = usePlaceOrder();
  const [chosenAddress, setChosenAddress] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);
  const [editingAddress, setEditingAddress] = useState(false);
  const [method, setMethod] = useState<PaymentMethod>("cod");
  const [card, setCard] = useState("");
  const [cardTouched, setCardTouched] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  // One key per attempt: a double click or retry cannot create a second order
  const [attemptKey, setAttemptKey] = useState(newKey);

  if (cart.isPending || addresses.isPending) return <CheckoutSkeleton />;
  if (cart.isError) return <FormError message={errorMessage(cart.error)} />;
  if (cart.data.items.length === 0 && !place.isPending && !failure) return <Navigate to="/cart" replace />;

  const saved = addresses.data ?? [];
  const addressId = chosenAddress ?? saved.find((a) => a.is_default)?.id ?? saved[0]?.id ?? null;
  const address: Address | undefined = saved.find((a) => a.id === addressId);
  const showForm = adding || saved.length === 0;
  // The address step stays open until there is an address and the shopper moves on
  const onAddressStep = editingAddress || showForm || address === undefined;
  const totals = cart.data.totals;
  const balance = Number(wallet.data?.balance ?? 0);
  const walletShort = method === "wallet_mock" && balance < Number(totals.total);
  const cardCheck = check(cardNumberSchema, card);
  const cardError = cardTouched && !cardCheck.ok ? cardCheck.errors.form : undefined;
  const ready = !onAddressStep && addressId !== null && cart.data.can_checkout && !walletShort && (method !== "card_mock" || cardCheck.ok);

  function submit() {
    if (addressId === null) return;
    setFailure(null);
    place.mutate(
      {
        key: attemptKey,
        input: {
          shipping_address_id: addressId,
          payment_method: method,
          card_number: method === "card_mock" && cardCheck.ok ? cardCheck.data : undefined,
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
      <CheckoutSteps current={onAddressStep ? "Address" : "Payment"} />
      <h1 className="mb-6 text-3xl font-bold">Checkout</h1>
      <div className="grid items-start gap-8 lg:grid-cols-[1fr_400px]">
        <div className="grid gap-4">
          <StepPanel
            n={1}
            title="Delivery address"
            open={onAddressStep}
            done={!onAddressStep}
            onChange={() => setEditingAddress(true)}
            summary={address && (
              <p className="flex items-start gap-2">
                <MapPin className="mt-0.5 size-4 shrink-0 text-brand" aria-hidden />
                <span><strong className="text-ink">{address.full_name}</strong>, {address.address_line_1}, {address.city} {address.pincode}</span>
              </p>
            )}
          >
            {showForm ? (
              <AddressForm
                onSaved={(a) => {
                  setChosenAddress(a.id);
                  setAdding(false);
                  setEditingAddress(false);
                }}
                onCancel={saved.length ? () => setAdding(false) : undefined}
              />
            ) : (
              <fieldset className="grid gap-3">
                <legend className="sr-only">Choose an address</legend>
                <div className="grid gap-3 sm:grid-cols-2">
                  {saved.map((a) => (
                    <label
                      key={a.id}
                      className={cn(
                        "relative flex cursor-pointer gap-3 rounded-xl border-2 p-4 transition-all",
                        addressId === a.id ? "border-brand bg-brand-50/60" : "border-border hover:border-brand-200",
                      )}
                    >
                      <input type="radio" name="address" checked={addressId === a.id} onChange={() => setChosenAddress(a.id)} className="mt-1 size-4 accent-brand" />
                      <AddressText address={a} />
                    </label>
                  ))}
                </div>
                <div className="flex flex-wrap gap-2 pt-1">
                  <Button onClick={() => setEditingAddress(false)} disabled={addressId === null}>Deliver here</Button>
                  <Button variant="outline" onClick={() => setAdding(true)}>Add a new address</Button>
                </div>
              </fieldset>
            )}
          </StepPanel>

          <StepPanel n={2} title="Payment method" open={!onAddressStep} done={false}>
            <fieldset>
              <legend className="sr-only">Choose how to pay</legend>
              <div className="grid gap-3 sm:grid-cols-2">
                {METHODS.map(({ value, label, hint, icon: Icon }) => {
                  const selected = method === value;
                  return (
                    <label
                      key={value}
                      className={cn(
                        "relative flex cursor-pointer gap-3 rounded-xl border-2 p-4 transition-all has-[:focus-visible]:ring-4 has-[:focus-visible]:ring-brand-100",
                        selected ? "border-brand bg-brand-50/60 shadow-sm" : "border-border hover:border-brand-200 hover:bg-slate-50",
                      )}
                    >
                      <input type="radio" name="method" value={value} checked={selected} onChange={() => setMethod(value)} className="sr-only" />
                      <span className={cn("grid size-11 shrink-0 place-items-center rounded-xl transition-colors", selected ? "bg-brand text-white" : "bg-muted text-slate-600")}>
                        <Icon className="size-5" aria-hidden />
                      </span>
                      <span className="grid flex-1 gap-0.5">
                        <span className="font-semibold text-ink">{label}</span>
                        <span className="text-xs text-muted-foreground">{hint}</span>
                        {value === "wallet_mock" && wallet.data && (
                          <span className="text-xs font-medium text-slate-700">Balance {formatINR(wallet.data.balance)}</span>
                        )}
                      </span>
                      <span aria-hidden className={cn("absolute right-3 top-3 grid size-5 place-items-center rounded-full border-2", selected ? "border-brand bg-brand text-white" : "border-slate-300")}>
                        {selected && <Check className="size-3" />}
                      </span>
                    </label>
                  );
                })}
              </div>
              {method === "card_mock" && (
                <div className="mt-4 grid max-w-sm gap-1.5">
                  <label htmlFor="card" className="text-sm font-medium text-slate-700">Card number</label>
                  <Input
                    id="card"
                    inputMode="numeric"
                    autoComplete="off"
                    value={card}
                    onChange={(e) => setCard(e.target.value)}
                    onBlur={() => setCardTouched(card.trim() !== "")}
                    placeholder="4111 1111 1111 1111"
                    maxLength={23}
                    aria-invalid={cardError ? true : undefined}
                    aria-describedby={cardError ? "card-error" : undefined}
                    className="font-mono tracking-wider"
                  />
                  <FieldError id="card-error" message={cardError} />
                </div>
              )}
              {walletShort && <p className="mt-3 text-sm font-medium text-danger">Not enough balance for this order.</p>}
            </fieldset>
          </StepPanel>
        </div>

        <Card className="grid gap-5 lg:sticky lg:top-36">
          <h2 className="text-lg font-bold">Order summary</h2>
          <ul className="grid gap-3 text-sm">
            {cart.data.items.map((i) => (
              <li key={i.id} className="flex items-center gap-3">
                <span className="relative size-12 shrink-0 overflow-hidden rounded-lg bg-muted">
                  {i.image_url && <img src={i.image_url} alt="" className="h-full w-full object-cover" />}
                  <span className="absolute -right-0 -top-0 grid h-5 min-w-5 place-items-center rounded-bl-lg bg-ink/80 px-1 text-[10px] font-bold text-white">{i.quantity}</span>
                </span>
                <span className="min-w-0 flex-1">
                  <span className="sr-only">{i.quantity} × </span>
                  <span className="line-clamp-1 font-medium">{i.product_name}</span>
                  {i.variant_name !== "Standard" && <span className="block text-xs text-muted-foreground">{i.variant_name}</span>}
                </span>
                <span className="font-semibold tabular-nums">{formatINR(i.line_total)}</span>
              </li>
            ))}
          </ul>
          <div className="border-t border-border pt-4">
            <PriceSummary totals={totals} couponCode={cart.data.coupon_code} />
          </div>
          <div aria-live="assertive">
            {failure && <FormError message={failure} />}
            {place.isError && <FormError message={errorMessage(place.error)} />}
            {place.isPending && method === "upi" && (
              <p role="status" className="flex items-center gap-2 rounded-xl bg-brand-50 p-3 text-sm text-brand-900">
                <Smartphone className="size-4 animate-pulse" aria-hidden /> Waiting for you to approve the payment in your UPI app…
              </p>
            )}
          </div>
          {!cart.data.can_checkout && (
            <p className="text-sm text-danger">Your cart needs attention. <Link to="/cart" className="underline">Review cart</Link></p>
          )}
          <Button size="lg" variant="accent" onClick={submit} disabled={!ready || place.isPending}>
            {place.isPending ? "Placing order…" : `Place order · ${formatINR(totals.total)}`}
          </Button>
          {onAddressStep && <p className="-mt-2 text-center text-xs text-muted-foreground">Confirm your delivery address to continue.</p>}
          <p className="flex items-center justify-center gap-1.5 text-xs text-muted-foreground">
            <Lock className="size-3.5" aria-hidden /> Demo payments — no real money moves
          </p>
        </Card>
      </div>
    </div>
  );
}
