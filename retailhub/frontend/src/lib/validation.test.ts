import { describe, expect, it } from "vitest";

import {
  addressSchema,
  cardNumberSchema,
  check,
  newProductSchema,
  productFieldsSchema,
  registerSchema,
  reviewSchema,
} from "./validation";

const account = { first_name: " Asha ", last_name: "Rao", email: "Asha@Example.com ", password: "long-pass-1", confirm: "long-pass-1" };

describe("register", () => {
  it("cleans the input and drops the confirmation", () => {
    expect(check(registerSchema, account)).toEqual({
      ok: true,
      data: { first_name: "Asha", last_name: "Rao", email: "asha@example.com", password: "long-pass-1" },
    });
  });

  it("explains each problem next to its field", () => {
    const result = check(registerSchema, { ...account, email: "asha@", password: "short", confirm: "other" });
    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(Object.keys(result.errors).sort()).toEqual(["confirm", "email", "password"]);
      expect(result.errors.password).toBe("Use at least 8 characters.");
    }
  });

  it("refuses passwords over bcrypt's 72 bytes", () => {
    const long = "ह".repeat(25); // 3 bytes each = 75 bytes
    expect(check(registerSchema, { ...account, password: long, confirm: long }).ok).toBe(false);
  });
});

describe("address", () => {
  const address = {
    label: "home", full_name: "Asha  Rao", phone: "+91 98765-43210", address_line_1: "12 MG Road", address_line_2: " ",
    city: "Pune", state: "Maharashtra", pincode: "411 001", is_default: false,
  };

  it("normalises phone, PIN code, spaces and an empty line 2", () => {
    const result = check(addressSchema, address);
    expect(result.ok && result.data).toMatchObject({ full_name: "Asha Rao", phone: "9876543210", pincode: "411001", address_line_2: null });
  });

  it.each([
    ["phone", "12345", "Enter a 10-digit Indian mobile number."],
    ["pincode", "011001", "A PIN code is 6 digits and does not start with 0."],
  ])("rejects a bad %s", (field, value, message) => {
    const result = check(addressSchema, { ...address, [field]: value });
    expect(!result.ok && result.errors[field]).toBe(message);
  });

  it("asks for a state when none was chosen", () => {
    const { state: _state, ...rest } = address;
    const result = check(addressSchema, rest);
    expect(!result.ok && result.errors.state).toBe("Choose a state.");
  });
});

describe("card number", () => {
  it("accepts the test cards and strips spaces", () => {
    expect(check(cardNumberSchema, "4111 1111 1111 1111")).toEqual({ ok: true, data: "4111111111111111" });
  });

  it("rejects a number that fails the Luhn check", () => {
    const result = check(cardNumberSchema, "4111 1111 1111 1112");
    expect(!result.ok && result.errors.form).toMatch(/not valid/);
  });
});

describe("review", () => {
  it("needs a rating and 10 characters", () => {
    const result = check(reviewSchema, { rating: 0, title: "", body: "too short" });
    expect(!result.ok && result.errors).toEqual({ rating: "Choose a star rating.", body: "Write at least 10 characters about the product." });
  });
});

describe("product", () => {
  const fields = {
    name: "Cotton Kurta", category_id: 3, brand: null, short_description: null, description: null, base_price: "999",
    sale_price: null, sale_start: null, sale_end: null, weight_grams: 250, tags: ["cotton"], is_featured: false, is_active: true,
  };

  it("checks prices and the sale window", () => {
    expect(check(productFieldsSchema, fields).ok).toBe(true);
    const sale = check(productFieldsSchema, { ...fields, sale_price: "1200" });
    expect(!sale.ok && sale.errors.sale_price).toBe("The sale price must be lower than the base price.");
    const window = check(productFieldsSchema, { ...fields, sale_start: "2026-12-10T00:00:00Z", sale_end: "2026-12-01T00:00:00Z" });
    expect(!window.ok && window.errors.sale_end).toBe("The sale must end after it starts.");
    const noCategory = check(productFieldsSchema, { ...fields, category_id: 0, base_price: "abc" });
    expect(!noCategory.ok && Object.keys(noCategory.errors).sort()).toEqual(["base_price", "category_id"]);
  });

  it("points at the variant that is wrong, and wants unique SKUs", () => {
    const variant = { sku: "K-1", name: "M", attributes: {}, price_override: null, low_stock_threshold: 10, initial_stock: 5 };
    const bad = check(newProductSchema, { sku: "K", variants: [variant, { ...variant, sku: "bad sku", initial_stock: -1 }] });
    expect(!bad.ok && bad.errors).toMatchObject({ sku: expect.any(String), "variants.1.sku": expect.any(String), "variants.1.initial_stock": "Stock cannot be negative." });
    const twice = check(newProductSchema, { sku: "KURTA", variants: [variant, { ...variant }] });
    expect(!twice.ok && twice.errors.variants).toBe("Each variant needs its own SKU.");
  });
});
