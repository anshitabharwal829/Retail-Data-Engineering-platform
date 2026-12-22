import { ArrowLeft, ExternalLink, ImagePlus, Plus, Star, Trash2 } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import {
  useAddImage,
  useAddVariant,
  useAdminProduct,
  useChangeStock,
  useCreateProduct,
  useInventoryLogs,
  usePrimaryImage,
  useUpdateProduct,
  useUpdateVariant,
} from "@/api/admin";
import { useCategories } from "@/api/catalog";
import { errorMessage } from "@/api/client";
import { FieldError, FormError } from "@/components/layout/FormField";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Select, fieldClass } from "@/components/ui/input";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { formatINR, formatIST } from "@/lib/format";
import { cn } from "@/lib/utils";
import { check, type FieldErrors, newProductSchema, productFieldsSchema } from "@/lib/validation";
import { useToasts } from "@/stores/toast";
import type { AdminProduct, AdminVariant, NewVariant, ProductFields } from "@/types/admin";

import { flatCategories } from "./Products";

// ---------- small helpers ----------

/** UTC ISO -> the value of a datetime-local input, shown in IST. */
export function toISTInput(isoUtc: string | null): string {
  if (!isoUtc) return "";
  return new Date(new Date(isoUtc).getTime() + 330 * 60_000).toISOString().slice(0, 16);
}

/** A datetime-local value typed in IST -> UTC ISO. */
export function fromISTInput(value: string): string | null {
  return value ? new Date(`${value}:00+05:30`).toISOString() : null;
}

/** "colour: Black, size: M" <-> {colour: "Black", size: "M"} */
export function parseAttributes(text: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const part of text.split(",")) {
    const [key, ...rest] = part.split(":");
    if (key?.trim() && rest.join(":").trim()) out[key.trim()] = rest.join(":").trim();
  }
  return out;
}
const attributesText = (a: Record<string, string>) => Object.entries(a).map(([k, v]) => `${k}: ${v}`).join(", ");

const text = (f: FormData, name: string) => String(f.get(name) ?? "").trim();
const orNull = (value: string) => value || null;

interface FieldProps {
  label: string;
  htmlFor: string;
  hint?: string;
  error?: string;
  className?: string;
  children: React.ReactNode;
}

function Field({ label, htmlFor, hint, error, className, children }: FieldProps) {
  return (
    <div className={cn("grid content-start gap-1.5", className)}>
      <label htmlFor={htmlFor} className="text-sm font-medium">{label}</label>
      {children}
      {hint && !error && <p className="text-xs text-muted-foreground">{hint}</p>}
      <FieldError id={`${htmlFor}-error`} message={error} />
    </div>
  );
}

/** aria-invalid and aria-describedby for an input whose Field shows `error`. */
const invalid = (id: string, error?: string) =>
  error ? { "aria-invalid": true as const, "aria-describedby": `${id}-error` } : {};

function Panel({ title, description, children, action }: { title: string; description?: string; children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <section className="rounded-2xl border border-border/70 bg-white p-5 shadow-card">
      <header className="mb-4 flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="font-semibold">{title}</h2>
          {description && <p className="text-xs text-muted-foreground">{description}</p>}
        </div>
        {action}
      </header>
      {children}
    </section>
  );
}

function readFields(f: FormData): ProductFields {
  return {
    name: text(f, "name"),
    category_id: Number(f.get("category_id")),
    brand: orNull(text(f, "brand")),
    short_description: orNull(text(f, "short_description")),
    description: orNull(text(f, "description")),
    base_price: text(f, "base_price"),
    sale_price: orNull(text(f, "sale_price")),
    sale_start: fromISTInput(text(f, "sale_start")),
    sale_end: fromISTInput(text(f, "sale_end")),
    weight_grams: text(f, "weight_grams") ? Number(text(f, "weight_grams")) : null,
    tags: text(f, "tags").split(",").map((t) => t.trim()).filter(Boolean),
    is_featured: f.get("is_featured") === "on",
    is_active: f.get("is_active") === "on",
  };
}

/** The product's own fields; the same inputs for a new product and an edit. */
function DetailsFields({ product, errors = {} }: { product?: AdminProduct; errors?: FieldErrors }) {
  const categories = useCategories();
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <Field label="Name" htmlFor="name" error={errors.name} className="sm:col-span-2">
        <Input id="name" {...invalid("name", errors.name)} name="name" required minLength={2} defaultValue={product?.name} />
      </Field>
      <Field label="Category" htmlFor="category_id" error={errors.category_id}>
        <Select id="category_id" {...invalid("category_id", errors.category_id)} name="category_id" required defaultValue={product?.category_id ?? ""}>
          <option value="" disabled>Choose a category</option>
          {flatCategories(categories.data).map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
        </Select>
      </Field>
      <Field label="Brand" htmlFor="brand" error={errors.brand}>
        <Input id="brand" {...invalid("brand", errors.brand)} name="brand" defaultValue={product?.brand ?? ""} />
      </Field>
      <Field label="Base price (₹)" htmlFor="base_price" error={errors.base_price}>
        <Input id="base_price" {...invalid("base_price", errors.base_price)} name="base_price" required inputMode="decimal" pattern="\d+(\.\d{1,2})?" defaultValue={product?.base_price} />
      </Field>
      <Field label="Sale price (₹)" htmlFor="sale_price" error={errors.sale_price} hint="Leave empty for no sale.">
        <Input id="sale_price" {...invalid("sale_price", errors.sale_price)} name="sale_price" inputMode="decimal" pattern="\d+(\.\d{1,2})?" defaultValue={product?.sale_price ?? ""} />
      </Field>
      <Field label="Sale starts (IST)" htmlFor="sale_start" error={errors.sale_start} hint="Empty: starts now.">
        <Input id="sale_start" {...invalid("sale_start", errors.sale_start)} name="sale_start" type="datetime-local" defaultValue={toISTInput(product?.sale_start ?? null)} />
      </Field>
      <Field label="Sale ends (IST)" htmlFor="sale_end" error={errors.sale_end} hint="Empty: no end date.">
        <Input id="sale_end" {...invalid("sale_end", errors.sale_end)} name="sale_end" type="datetime-local" defaultValue={toISTInput(product?.sale_end ?? null)} />
      </Field>
      <Field label="Short description" htmlFor="short_description" error={errors.short_description} className="sm:col-span-2">
        <Input id="short_description" {...invalid("short_description", errors.short_description)} name="short_description" maxLength={500} defaultValue={product?.short_description ?? ""} />
      </Field>
      <Field label="Description" htmlFor="description" error={errors.description} className="sm:col-span-2">
        <textarea id="description" {...invalid("description", errors.description)} name="description" rows={5} maxLength={10000} defaultValue={product?.description ?? ""} className={cn(fieldClass, "h-auto py-2.5")} />
      </Field>
      <Field label="Tags" htmlFor="tags" error={errors.tags} hint="Separate with commas.">
        <Input id="tags" {...invalid("tags", errors.tags)} name="tags" defaultValue={product?.tags.join(", ")} />
      </Field>
      <Field label="Weight (grams)" htmlFor="weight_grams" error={errors.weight_grams}>
        <Input id="weight_grams" {...invalid("weight_grams", errors.weight_grams)} name="weight_grams" type="number" min={0} defaultValue={product?.weight_grams ?? ""} />
      </Field>
      <div className="flex flex-wrap gap-5 sm:col-span-2">
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" name="is_active" defaultChecked={product?.is_active ?? true} className="size-4 accent-brand" /> Visible in the shop</label>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" name="is_featured" defaultChecked={product?.is_featured ?? false} className="size-4 accent-brand" /> Featured on the home page</label>
      </div>
    </div>
  );
}

// ---------- new product ----------

const blankVariant = (): NewVariant & { key: number; attributesText: string } => ({
  key: Math.random(), sku: "", name: "", attributes: {}, attributesText: "", price_override: null, low_stock_threshold: 10, initial_stock: 0,
});

function NewProduct() {
  const navigate = useNavigate();
  const create = useCreateProduct();
  const toast = useToasts((s) => s.show);
  const [variants, setVariants] = useState([blankVariant()]);
  const [errors, setErrors] = useState<FieldErrors>({});

  function edit(key: number, change: Partial<ReturnType<typeof blankVariant>>) {
    setVariants((list) => list.map((v) => (v.key === key ? { ...v, ...change } : v)));
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    const fields = check(productFieldsSchema, readFields(f));
    const rest = check(newProductSchema, {
      sku: text(f, "sku"),
      variants: variants.map(({ key: _key, attributesText: attrs, ...v }) => ({ ...v, attributes: parseAttributes(attrs) })),
    });
    if (!fields.ok || !rest.ok) {
      setErrors({ ...(fields.ok ? {} : fields.errors), ...(rest.ok ? {} : rest.errors) });
      return;
    }
    setErrors({});
    create.mutate(
      { ...fields.data, ...rest.data },
      {
        onSuccess: (product) => {
          toast({ title: `${product.name} created` });
          navigate(`/admin/products/${product.id}`, { replace: true });
        },
      },
    );
  }

  return (
    <form noValidate onSubmit={submit} className="grid grid-cols-1 gap-6">
      <Panel title="Details">
        <Field label="Product SKU" htmlFor="sku" hint="Letters, numbers, dots, dashes. Cannot be changed later." error={errors.sku} className="mb-4 sm:w-1/2">
          <Input id="sku" name="sku" {...invalid("sku", errors.sku)} required minLength={2} pattern="[A-Za-z0-9][A-Za-z0-9._\-]*" />
        </Field>
        <DetailsFields errors={errors} />
      </Panel>

      <Panel
        title="Variants"
        description="Every product needs at least one. Opening stock is logged as a restock."
        action={<Button type="button" variant="outline" size="sm" onClick={() => setVariants([...variants, blankVariant()])}><Plus className="size-4" aria-hidden /> Add variant</Button>}
      >
        <div className="grid gap-3">
          {variants.map((v, i) => (
            <fieldset key={v.key} className="grid gap-3 rounded-xl border border-border p-3 sm:grid-cols-6">
              <legend className="px-1 text-xs font-semibold text-slate-500">Variant {i + 1}</legend>
              <Field label="SKU" htmlFor={`v-sku-${v.key}`} error={errors[`variants.${i}.sku`]}><Input id={`v-sku-${v.key}`} {...invalid(`v-sku-${v.key}`, errors[`variants.${i}.sku`])} required value={v.sku} onChange={(e) => edit(v.key, { sku: e.target.value })} className="h-10" /></Field>
              <Field label="Name" htmlFor={`v-name-${v.key}`} error={errors[`variants.${i}.name`]}><Input id={`v-name-${v.key}`} {...invalid(`v-name-${v.key}`, errors[`variants.${i}.name`])} required placeholder="Black / M" value={v.name} onChange={(e) => edit(v.key, { name: e.target.value })} className="h-10" /></Field>
              <Field label="Attributes" htmlFor={`v-attr-${v.key}`} className="sm:col-span-2"><Input id={`v-attr-${v.key}`} placeholder="colour: Black, size: M" value={v.attributesText} onChange={(e) => edit(v.key, { attributesText: e.target.value })} className="h-10" /></Field>
              <Field label="Price (₹)" htmlFor={`v-price-${v.key}`} error={errors[`variants.${i}.price_override`]}><Input id={`v-price-${v.key}`} {...invalid(`v-price-${v.key}`, errors[`variants.${i}.price_override`])} placeholder="Base price" inputMode="decimal" value={v.price_override ?? ""} onChange={(e) => edit(v.key, { price_override: e.target.value || null })} className="h-10" /></Field>
              <div className="flex items-end gap-2">
                <Field label="Stock" htmlFor={`v-stock-${v.key}`} error={errors[`variants.${i}.initial_stock`]} className="flex-1"><Input id={`v-stock-${v.key}`} {...invalid(`v-stock-${v.key}`, errors[`variants.${i}.initial_stock`])} type="number" min={0} value={v.initial_stock} onChange={(e) => edit(v.key, { initial_stock: Number(e.target.value) })} className="h-10" /></Field>
                <Button type="button" variant="ghost" size="icon" aria-label={`Remove variant ${i + 1}`} disabled={variants.length === 1} onClick={() => setVariants(variants.filter((x) => x.key !== v.key))}>
                  <Trash2 className="size-4" aria-hidden />
                </Button>
              </div>
            </fieldset>
          ))}
        </div>
      </Panel>

      <FormError message={errors.variants ?? errors.form ?? null} />
      {create.isError && <FormError message={errorMessage(create.error)} />}
      <div className="flex gap-3">
        <Button type="submit" disabled={create.isPending}>{create.isPending ? "Creating…" : "Create product"}</Button>
        <Button type="button" variant="outline" asChild><Link to="/admin/products">Cancel</Link></Button>
      </div>
    </form>
  );
}

// ---------- existing product ----------

function StockForm({ variant }: { variant: AdminVariant }) {
  const change = useChangeStock();
  const [error, setError] = useState<string | null>(null);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const f = new FormData(form);
    const amount = Number(f.get("amount"));
    const kind = String(f.get("kind")) as "restock" | "remove" | "set";
    const delta = kind === "set" ? amount - variant.stock : kind === "remove" ? -amount : amount;
    if (!Number.isInteger(delta) || delta === 0) return setError(kind === "set" ? "That is already the stock." : "Enter a number above 0.");
    setError(null);
    change.mutate(
      { id: variant.id, change: delta, change_type: kind === "restock" ? "restock" : "adjustment", notes: orNull(text(f, "notes")) },
      { onSuccess: () => form.reset(), onError: (e) => setError(errorMessage(e)) },
    );
  }

  return (
    <form onSubmit={submit} className="flex flex-wrap items-center gap-2" aria-label={`Change stock of ${variant.sku}`}>
      <select name="kind" aria-label="How" className="h-9 rounded-lg border border-border bg-white px-2 text-sm">
        <option value="restock">Add (restock)</option>
        <option value="remove">Remove</option>
        <option value="set">Set to</option>
      </select>
      <input name="amount" type="number" min={0} required aria-label="Quantity" className="h-9 w-20 rounded-lg border border-border px-2 text-sm" />
      <input name="notes" placeholder="Reason" aria-label="Reason" maxLength={500} className="h-9 w-36 rounded-lg border border-border px-2 text-sm" />
      <Button type="submit" size="sm" variant="soft" disabled={change.isPending}>Save</Button>
      {error && <p role="alert" className="w-full text-xs text-danger">{error}</p>}
    </form>
  );
}

function VariantRow({ variant, basePrice }: { variant: AdminVariant; basePrice: string }) {
  const update = useUpdateVariant();
  const [price, setPrice] = useState(variant.price_override ?? "");
  const low = variant.stock <= variant.low_stock_threshold;

  function savePrice() {
    if ((variant.price_override ?? "") === price) return;
    update.mutate(price ? { id: variant.id, price_override: price } : { id: variant.id, clear_price_override: true });
  }

  return (
    <tr className={cn("border-t border-border align-top", !variant.is_active && "opacity-60")}>
      <td className="p-3">
        <p className="font-medium">{variant.name}</p>
        <p className="text-xs text-muted-foreground">{variant.sku}{Object.keys(variant.attributes).length > 0 && ` · ${attributesText(variant.attributes)}`}</p>
      </td>
      <td className="p-3">
        <input
          aria-label={`Price of ${variant.sku}`}
          placeholder={formatINR(basePrice)}
          inputMode="decimal"
          value={price}
          onChange={(e) => setPrice(e.target.value)}
          onBlur={savePrice}
          className="h-9 w-24 rounded-lg border border-border px-2 text-sm"
        />
        <p className="mt-1 text-xs text-muted-foreground">Sells at {formatINR(variant.price)}</p>
      </td>
      <td className="p-3 text-right">
        <p className={cn("text-lg font-semibold tabular-nums", variant.stock === 0 ? "text-danger" : low && "text-warning")}>{variant.stock}</p>
        <p className="text-xs text-muted-foreground">alert at {variant.low_stock_threshold}</p>
      </td>
      <td className="p-3"><StockForm variant={variant} /></td>
      <td className="p-3">
        <label className="flex items-center gap-2 whitespace-nowrap text-sm">
          <input type="checkbox" checked={variant.is_active} onChange={(e) => update.mutate({ id: variant.id, is_active: e.target.checked })} className="size-4 accent-brand" />
          On sale
        </label>
        {update.isError && <p role="alert" className="mt-1 text-xs text-danger">{errorMessage(update.error)}</p>}
      </td>
    </tr>
  );
}

function AddVariantForm({ productId }: { productId: number }) {
  const add = useAddVariant(productId);
  return (
    <form
      className="mt-4 grid gap-3 rounded-xl bg-slate-50 p-3 sm:grid-cols-[1fr_1fr_1.5fr_0.8fr_0.6fr_auto] sm:items-end"
      onSubmit={(event) => {
        event.preventDefault();
        const form = event.currentTarget;
        const f = new FormData(form);
        add.mutate(
          { sku: text(f, "sku"), name: text(f, "name"), attributes: parseAttributes(text(f, "attributes")), price_override: orNull(text(f, "price")), low_stock_threshold: 10, initial_stock: Number(f.get("stock") || 0) },
          { onSuccess: () => form.reset() },
        );
      }}
    >
      <Field label="New variant SKU" htmlFor="nv-sku"><Input id="nv-sku" name="sku" required className="h-10" /></Field>
      <Field label="Name" htmlFor="nv-name"><Input id="nv-name" name="name" required className="h-10" /></Field>
      <Field label="Attributes" htmlFor="nv-attr"><Input id="nv-attr" name="attributes" placeholder="colour: Red" className="h-10" /></Field>
      <Field label="Price (₹)" htmlFor="nv-price"><Input id="nv-price" name="price" inputMode="decimal" placeholder="Base" className="h-10" /></Field>
      <Field label="Stock" htmlFor="nv-stock"><Input id="nv-stock" name="stock" type="number" min={0} defaultValue={0} className="h-10" /></Field>
      <Button type="submit" variant="outline" disabled={add.isPending}>Add</Button>
      {add.isError && <div className="sm:col-span-6"><FormError message={errorMessage(add.error)} /></div>}
    </form>
  );
}

function Images({ product }: { product: AdminProduct }) {
  const add = useAddImage(product.id);
  const primary = usePrimaryImage(product.id);
  return (
    <Panel title="Images" description="Up to 10. The primary image shows on product cards.">
      <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {product.images.map((image) => (
          <li key={image.id} className={cn("overflow-hidden rounded-xl border", image.is_primary ? "border-brand ring-2 ring-brand-100" : "border-border")}>
            <img src={image.url} alt={image.alt_text ?? ""} className="aspect-square w-full bg-muted object-cover" />
            <div className="p-2 text-center">
              {image.is_primary ? (
                <span className="inline-flex items-center gap-1 text-xs font-semibold text-brand"><Star className="size-3.5 fill-current" aria-hidden /> Primary</span>
              ) : (
                <button type="button" onClick={() => primary.mutate(image.id)} className="text-xs font-medium text-slate-600 hover:text-brand">Make primary</button>
              )}
            </div>
          </li>
        ))}
      </ul>
      <form
        className="mt-4 flex flex-wrap items-end gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          const form = event.currentTarget;
          const f = new FormData(form);
          add.mutate({ url: text(f, "url"), alt_text: orNull(text(f, "alt")) }, { onSuccess: () => form.reset() });
        }}
      >
        <Field label="Image URL" htmlFor="img-url" hint="https://… or a path on this site, such as /static/…" className="min-w-64 flex-1">
          <Input id="img-url" name="url" required pattern="(https://|/).*" className="h-10" />
        </Field>
        <Field label="Alt text" htmlFor="img-alt" className="w-48"><Input id="img-alt" name="alt" className="h-10" /></Field>
        <Button type="submit" variant="outline" disabled={add.isPending || product.images.length >= 10}><ImagePlus className="size-4" aria-hidden /> Add image</Button>
      </form>
      {(add.isError || primary.isError) && <FormError message={errorMessage(add.error ?? primary.error)} />}
    </Panel>
  );
}

function InventoryHistory({ productId }: { productId: number }) {
  const logs = useInventoryLogs(productId);
  return (
    <Panel title="Stock history" description="Every change, from inventory_logs. Newest first.">
      {logs.data?.length === 0 && <p className="text-sm text-muted-foreground">No stock changes yet.</p>}
      {!!logs.data?.length && (
        <div className="max-h-96 overflow-auto">
          <table className="w-full text-left text-sm">
            <thead className="sticky top-0 bg-white text-xs font-semibold uppercase tracking-wider text-slate-500">
              <tr><th className="py-2 pr-3">When</th><th className="py-2 pr-3">Variant</th><th className="py-2 pr-3">Why</th><th className="py-2 pr-3 text-right">Change</th><th className="py-2 text-right">Stock</th></tr>
            </thead>
            <tbody>
              {logs.data.map((log) => (
                <tr key={log.id} className="border-t border-border">
                  <td className="py-2 pr-3 whitespace-nowrap">{formatIST(log.created_at)}</td>
                  <td className="py-2 pr-3">{log.variant_sku}</td>
                  <td className="py-2 pr-3">
                    <span className="capitalize">{log.change_type}</span>
                    {log.reference_type === "order" && log.reference_id && <> · <Link to={`/admin/orders/${log.reference_id}`} className="text-brand hover:text-brand-800">{log.reference_id}</Link></>}
                    {log.notes && <span className="block text-xs text-muted-foreground">{log.notes}</span>}
                  </td>
                  <td className={cn("py-2 pr-3 text-right font-semibold tabular-nums", log.quantity_change > 0 ? "text-success" : "text-danger")}>
                    {log.quantity_change > 0 ? "+" : ""}{log.quantity_change}
                  </td>
                  <td className="py-2 text-right tabular-nums text-muted-foreground">{log.previous_quantity} → <span className="text-ink">{log.new_quantity}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}

function EditProduct({ id }: { id: number }) {
  const product = useAdminProduct(id);
  const update = useUpdateProduct(id);
  const toast = useToasts((s) => s.show);
  const [errors, setErrors] = useState<FieldErrors>({});

  if (product.isError) return <FormError message={errorMessage(product.error)} />;
  const p = product.data;
  if (!p) return <LoadingRegion label="Loading the product"><Skeleton className="h-96" /></LoadingRegion>;

  return (
    <div className="grid grid-cols-1 gap-6">
      <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
        <span>{p.sku}</span>·<span>Updated {formatIST(p.updated_at)}</span>
        {!p.is_active && <Badge>Hidden</Badge>}
        <Link to={`/product/${p.slug}`} className="ml-auto inline-flex items-center gap-1 font-medium text-brand hover:text-brand-800">View in shop <ExternalLink className="size-3.5" aria-hidden /></Link>
      </div>

      <Panel title="Details" description="The link (/product/{slug}) stays the same when the name changes.">
        <form
          key={p.updated_at}
          noValidate
          onSubmit={(event) => {
            event.preventDefault();
            const result = check(productFieldsSchema, readFields(new FormData(event.currentTarget)));
            if (!result.ok) return setErrors(result.errors);
            setErrors({});
            update.mutate(result.data, { onSuccess: () => toast({ title: "Product saved" }) });
          }}
        >
          <DetailsFields product={p} errors={errors} />
          {update.isError && <FormError message={errorMessage(update.error)} />}
          <Button type="submit" className="mt-5" disabled={update.isPending}>{update.isPending ? "Saving…" : "Save changes"}</Button>
        </form>
      </Panel>

      <Panel title="Variants & stock" description="Price empty = the product's price. Stock changes are logged; removing more than is in stock is refused.">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              <tr><th className="p-3">Variant</th><th className="p-3">Price</th><th className="p-3 text-right">Stock</th><th className="p-3">Change stock</th><th className="p-3">Sell</th></tr>
            </thead>
            <tbody>{p.variants.map((v) => <VariantRow key={`${v.id}-${v.price_override}`} variant={v} basePrice={p.current_price} />)}</tbody>
          </table>
        </div>
        <AddVariantForm productId={p.id} />
      </Panel>

      <Images product={p} />
      <InventoryHistory productId={p.id} />
    </div>
  );
}

export default function ProductEditor() {
  const { productId } = useParams();
  const isNew = productId === undefined;
  return (
    <section>
      <Link to="/admin/products" className="mb-3 inline-flex items-center gap-1 text-sm font-medium text-slate-600 hover:text-brand"><ArrowLeft className="size-4" aria-hidden /> Products</Link>
      <h1 className="mb-6 text-3xl font-bold">{isNew ? "New product" : "Edit product"}</h1>
      {isNew ? <NewProduct /> : <EditProduct id={Number(productId)} />}
    </section>
  );
}
