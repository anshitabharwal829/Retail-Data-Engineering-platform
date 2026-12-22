/**
 * Form validation with Zod. The rules mirror the backend's Pydantic schemas, so a
 * shopper sees a clear message next to the field before anything is sent. The API
 * still validates everything: these checks are for the person, not for security.
 */
import { z } from "zod";

export type FieldErrors = Record<string, string>;

export type Checked<T> = { ok: true; data: T } | { ok: false; errors: FieldErrors };

/** Run a schema; errors are keyed by field path ("email", "variants.0.sku"), or "form". */
export function check<T>(schema: z.ZodType<T>, input: unknown): Checked<T> {
  const result = schema.safeParse(input);
  if (result.success) return { ok: true, data: result.data };
  const errors: FieldErrors = {};
  for (const issue of result.error.issues) {
    const key = issue.path.length ? issue.path.join(".") : "form";
    errors[key] ??= issue.message; // the first problem per field is enough
  }
  return { ok: false, errors };
}

/** A form's text fields as a plain object (file inputs are skipped). */
export function formValues(data: FormData): Record<string, string> {
  const out: Record<string, string> = {};
  data.forEach((value, key) => {
    if (typeof value === "string") out[key] = value;
  });
  return out;
}

const squash = (value: string) => value.split(/\s+/).filter(Boolean).join(" ");
const optionalText = (max: number, label: string) =>
  z.string().trim().max(max, `${label} can be at most ${max} characters.`).transform((v) => v || null);

// ---------- account ----------

const utf8Length = (value: string) => new TextEncoder().encode(value).length;

export const passwordSchema = z
  .string()
  .min(8, "Use at least 8 characters.")
  .refine((v) => utf8Length(v) <= 72, "The password is too long (72 bytes at most).");

export const registerSchema = z
  .object({
    first_name: z.string().trim().min(1, "Enter your first name.").max(100, "At most 100 characters."),
    last_name: z.string().trim().min(1, "Enter your last name.").max(100, "At most 100 characters."),
    email: z.string().trim().toLowerCase().pipe(z.email("Enter a valid email address, like name@example.com.")),
    password: passwordSchema,
    confirm: z.string(),
  })
  .refine((v) => v.password === v.confirm, { path: ["confirm"], message: "The two passwords do not match." })
  .transform(({ confirm: _confirm, ...account }) => account);

// ---------- addresses and checkout ----------

/** Indian mobile number: 10 digits starting 6-9; spaces, dashes and +91 or 0 in front are fine. */
export const phoneSchema = z
  .string()
  .transform((v) => v.replace(/[\s\-()]/g, "").replace(/^(\+?91|0)(?=\d{10}$)/, ""))
  .refine((v) => /^[6-9]\d{9}$/.test(v), "Enter a 10-digit Indian mobile number.");

export const addressSchema = z.object({
  label: z.enum(["home", "work", "other"]),
  full_name: z.string().transform(squash).pipe(z.string().min(2, "Enter the full name.").max(200, "At most 200 characters.")),
  phone: phoneSchema,
  address_line_1: z.string().transform(squash).pipe(z.string().min(3, "Enter the house number and street.").max(255, "At most 255 characters.")),
  address_line_2: optionalText(255, "Address line 2"),
  city: z.string().transform(squash).pipe(z.string().min(2, "Enter the city.").max(100, "At most 100 characters.")),
  state: z.string({ error: "Choose a state." }).min(2, "Choose a state."),
  pincode: z
    .string()
    .transform((v) => v.replace(/\s/g, ""))
    .refine((v) => /^[1-9]\d{5}$/.test(v), "A PIN code is 6 digits and does not start with 0."),
  is_default: z.boolean(),
});

/** Luhn checksum, the same check the API (and real card forms) use. */
export function luhnValid(digits: string): boolean {
  let total = 0;
  for (let i = 0; i < digits.length; i++) {
    let d = Number(digits[digits.length - 1 - i]);
    if (i % 2) d = d * 2 > 9 ? d * 2 - 9 : d * 2;
    total += d;
  }
  return total % 10 === 0;
}

export const cardNumberSchema = z
  .string()
  .transform((v) => v.replace(/[\s-]/g, ""))
  .refine((v) => /^\d{12,19}$/.test(v), "A card number has 12 to 19 digits.")
  .refine(luhnValid, "This card number is not valid. Check the digits.");

// ---------- reviews ----------

export const reviewSchema = z.object({
  rating: z.number().int().min(1, "Choose a star rating.").max(5),
  title: optionalText(120, "The title"),
  body: z
    .string()
    .trim()
    .min(10, "Write at least 10 characters about the product.")
    .max(2000, "Keep the review under 2,000 characters."),
});

// ---------- admin products ----------

const money = (label: string) =>
  z
    .string()
    .trim()
    .regex(/^\d{1,8}(\.\d{1,2})?$/, `${label}: enter an amount such as 499 or 499.50.`)
    .refine((v) => Number(v) > 0, `${label} must be more than ₹0.`);

const sku = z
  .string()
  .trim()
  .min(2, "A SKU has at least 2 characters.")
  .max(64, "A SKU has at most 64 characters.")
  .regex(/^[A-Za-z0-9][A-Za-z0-9._-]*$/, "Use letters, numbers, dots and dashes (start with a letter or number).");

export const productFieldsSchema = z
  .object({
    name: z.string().trim().min(2, "Enter the product name.").max(255, "At most 255 characters."),
    category_id: z.number().int().positive("Choose a category."),
    brand: z.string().max(100, "At most 100 characters.").nullable(),
    short_description: z.string().max(500, "At most 500 characters.").nullable(),
    description: z.string().max(10_000, "At most 10,000 characters.").nullable(),
    base_price: money("The base price"),
    sale_price: money("The sale price").nullable(),
    sale_start: z.string().nullable(),
    sale_end: z.string().nullable(),
    weight_grams: z.number().int("Whole grams only.").min(0, "The weight cannot be negative.").max(1_000_000, "At most 1,000,000 g.").nullable(),
    tags: z.array(z.string().max(40, "Tags have at most 40 characters.")).max(20, "At most 20 tags."),
    is_featured: z.boolean(),
    is_active: z.boolean(),
  })
  .refine((p) => p.sale_price === null || Number(p.sale_price) < Number(p.base_price), {
    path: ["sale_price"],
    message: "The sale price must be lower than the base price.",
  })
  .refine((p) => !p.sale_start || !p.sale_end || new Date(p.sale_end) > new Date(p.sale_start), {
    path: ["sale_end"],
    message: "The sale must end after it starts.",
  });

export const newVariantSchema = z.object({
  sku,
  name: z.string().trim().min(1, "Name the variant, e.g. Black / M.").max(120, "At most 120 characters."),
  attributes: z.record(z.string(), z.string()),
  price_override: money("The variant price").nullable(),
  low_stock_threshold: z.number().int().min(0).max(100_000),
  initial_stock: z.number().int("Whole units only.").min(0, "Stock cannot be negative.").max(100_000, "At most 100,000."),
});

export const newProductSchema = z
  .object({ sku, variants: z.array(newVariantSchema).min(1, "Add at least one variant.").max(50, "At most 50 variants.") })
  .refine((p) => new Set(p.variants.map((v) => v.sku.toLowerCase())).size === p.variants.length, {
    path: ["variants"],
    message: "Each variant needs its own SKU.",
  });
