import { type FormEvent, useState } from "react";

import { errorMessage } from "@/api/client";
import { useAddAddress } from "@/api/orders";
import { FieldError, FormError, FormField } from "@/components/layout/FormField";
import { Button } from "@/components/ui/button";
import { addressSchema, check, type FieldErrors, formValues } from "@/lib/validation";
import type { Address } from "@/types/order";

const STATES = [
  "Andaman and Nicobar Islands", "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chandigarh",
  "Chhattisgarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Goa", "Gujarat", "Haryana",
  "Himachal Pradesh", "Jammu and Kashmir", "Jharkhand", "Karnataka", "Kerala", "Ladakh", "Lakshadweep",
  "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Puducherry",
  "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand",
  "West Bengal",
];

export function AddressForm({ onSaved, onCancel }: { onSaved: (address: Address) => void; onCancel?: () => void }) {
  const add = useAddAddress();
  const [errors, setErrors] = useState<FieldErrors>({});

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    const result = check(addressSchema, { ...formValues(f), is_default: f.get("is_default") === "on" });
    if (!result.ok) {
      setErrors(result.errors);
      return;
    }
    setErrors({});
    add.mutate(result.data, { onSuccess: onSaved });
  }

  return (
    <form noValidate onSubmit={onSubmit} className="grid gap-3" aria-label="New address">
      <FormError message={add.isError ? errorMessage(add.error) : null} />
      <div className="grid gap-3 sm:grid-cols-2">
        <FormField label="Full name" id="full_name" autoComplete="name" required minLength={2} error={errors.full_name} />
        <FormField label="Mobile number" id="phone" type="tel" autoComplete="tel-national" required inputMode="tel" placeholder="98765 43210" error={errors.phone} />
      </div>
      <FormField label="Address line 1" id="address_line_1" autoComplete="address-line1" required minLength={3} error={errors.address_line_1} />
      <FormField label="Address line 2 (optional)" id="address_line_2" autoComplete="address-line2" error={errors.address_line_2} />
      <div className="grid gap-3 sm:grid-cols-3">
        <FormField label="City" id="city" autoComplete="address-level2" required error={errors.city} />
        <div className="grid gap-1.5">
          <label htmlFor="state" className="text-sm font-medium text-slate-700">State</label>
          <select id="state" name="state" required autoComplete="address-level1" defaultValue="" aria-invalid={errors.state ? true : undefined} aria-describedby={errors.state ? "state-error" : undefined} className="h-11 rounded-xl border border-border bg-white px-3 text-sm shadow-sm focus-visible:border-brand-500 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-brand-100">
            <option value="" disabled>Choose…</option>
            {STATES.map((s) => <option key={s}>{s}</option>)}
          </select>
          <FieldError id="state-error" message={errors.state} />
        </div>
        <FormField label="PIN code" id="pincode" autoComplete="postal-code" required inputMode="numeric" pattern="[1-9][0-9]{5}" title="6 digits, not starting with 0" error={errors.pincode} />
      </div>
      <div className="flex flex-wrap items-center gap-4 text-sm">
        <label className="flex items-center gap-2">
          Save as
          <select name="label" defaultValue="home" className="h-9 rounded-xl border border-border bg-white px-3 shadow-sm">
            <option value="home">Home</option>
            <option value="work">Work</option>
            <option value="other">Other</option>
          </select>
        </label>
        <label className="flex items-center gap-2">
          <input type="checkbox" name="is_default" className="h-4 w-4 accent-brand" /> Make this my default
        </label>
      </div>
      <div className="flex gap-2">
        <Button type="submit" disabled={add.isPending}>{add.isPending ? "Saving…" : "Save address"}</Button>
        {onCancel && <Button type="button" variant="ghost" onClick={onCancel}>Cancel</Button>}
      </div>
    </form>
  );
}

export function AddressText({ address }: { address: Address }) {
  return (
    <address className="text-sm not-italic">
      <strong>{address.full_name}</strong> · {address.phone}
      <br />
      {address.address_line_1}
      {address.address_line_2 && <>, {address.address_line_2}</>}
      <br />
      {address.city}, {address.state} {address.pincode}
    </address>
  );
}
