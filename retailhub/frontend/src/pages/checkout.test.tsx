import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AppRoutes } from "@/App";
import { api } from "@/api/client";
import { useAuth } from "@/stores/auth";
import type { Cart } from "@/types/cart";
import type { Address, Order } from "@/types/order";

const totals = { subtotal: "1200.00", discount: "0.00", tax: "183.05", shipping: "0.00", total: "1200.00", free_shipping_remaining: "0.00" };
const cart: Cart = {
  items: [{ id: 1, variant_id: 7, product_slug: "game", product_name: "Board Game", variant_name: "Standard", attributes: {},
    image_url: null, quantity: 1, unit_price: "1200.00", price_when_added: "1200.00", line_total: "1200.00", stock_quantity: 3, problem: null }],
  item_count: 1, coupon_code: null, coupon_error: null, totals, can_checkout: true,
};
const home: Address = { id: 5, label: "home", full_name: "Asha Rao", phone: "9876543210", address_line_1: "12 MG Road",
  address_line_2: null, city: "Bengaluru", state: "Karnataka", pincode: "560001", country: "India", is_default: true };

function order(extra: Partial<Order>): Order {
  return { order_number: "RH-20261222-0001", status: "confirmed", payment_method: "card_mock", payment_status: "paid",
    subtotal: "1200.00", discount_amount: "0.00", tax_amount: "183.05", shipping_amount: "0.00", total_amount: "1200.00",
    currency: "INR", coupon_code: null, cancel_reason: null, notes: null, created_at: "2026-12-22T06:30:00Z",
    items: [{ variant_id: 7, product_slug: "game", image_url: null, product_name: "Board Game", variant_name: "Standard",
      quantity: 1, unit_price: "1200.00", discount_per_unit: "0.00", tax_per_unit: "183.05", line_total: "1200.00" }],
    history: [], shipping_address: home, billing_address: home, can_cancel: true, can_return: false, ...extra };
}

let posts: { url: string; body: Record<string, unknown>; key?: string }[] = [];
let orderResponses: Order[] = [];

beforeEach(() => {
  posts = [];
  useAuth.getState().signIn({ id: 1, email: "a@example.com", first_name: "Asha", last_name: "Rao", role: "customer", is_verified: true, created_at: "" }, "t");
  vi.spyOn(api, "get").mockImplementation((async (url: string) => {
    const data: Record<string, unknown> = {
      "/cart": cart, "/me/addresses": [home], "/me/wallet": { balance: "500.00" }, "/categories": [],
      "/orders/RH-20261222-0002": order({ order_number: "RH-20261222-0002" }),
    };
    if (!(url in data)) throw Object.assign(new Error(url), { isAxiosError: true, response: { status: 404 } });
    return { data: data[url] };
  }) as unknown as typeof api.get);
  vi.spyOn(api, "post").mockImplementation((async (url: string, body: Record<string, unknown>, config?: { headers?: Record<string, string> }) => {
    if (url.startsWith("/events/")) return { data: { id: 1 } }; // page-view tracking
    posts.push({ url, body, key: config?.headers?.["Idempotency-Key"] });
    return { data: orderResponses.shift() };
  }) as unknown as typeof api.post);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}><AppRoutes /></MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("checkout", () => {
  it("uses the default address and blocks a wallet that is too small", async () => {
    renderAt("/checkout");
    // A saved default address is picked and its step collapses to a summary
    expect(await screen.findByRole("button", { name: "Change" })).toBeTruthy();
    expect(screen.queryByRole("radio", { name: /Asha Rao/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    expect(screen.getByRole("radio", { name: /Asha Rao/ })).toHaveProperty("checked", true);
    expect(screen.getByRole("button", { name: /Place order/ })).toHaveProperty("disabled", true);
    fireEvent.click(screen.getByRole("button", { name: "Deliver here" }));
    fireEvent.click(screen.getByRole("radio", { name: /RetailHub wallet/ }));
    expect(screen.getByText("Not enough balance for this order.")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Place order/ })).toHaveProperty("disabled", true);
  });

  it("shows a declined card, retries with a new key, then shows the order", async () => {
    orderResponses = [
      order({ status: "cancelled", payment_status: "failed", history: [{ from_status: "pending", to_status: "cancelled", notes: "Card declined by the bank", created_at: "" }] }),
      order({ order_number: "RH-20261222-0002" }),
    ];
    renderAt("/checkout");
    fireEvent.click(await screen.findByRole("radio", { name: /Card/ }));
    fireEvent.change(screen.getByLabelText("Card number"), { target: { value: "4000 0000 0000 0002" } });
    fireEvent.click(screen.getByRole("button", { name: "Place order · ₹1,200" }));

    expect(await screen.findByText(/Card declined by the bank/)).toBeTruthy();
    expect(posts[0].body).toMatchObject({ shipping_address_id: 5, payment_method: "card_mock", expected_total: "1200.00" });

    fireEvent.change(screen.getByLabelText("Card number"), { target: { value: "4111 1111 1111 1111" } });
    fireEvent.click(screen.getByRole("button", { name: /Place order/ }));
    expect(await screen.findByText("Thank you! Your order is placed.")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Order RH-20261222-0002" })).toBeTruthy();
    expect(posts).toHaveLength(2);
    expect(posts[0].key).toBeTruthy();
    expect(posts[1].key).not.toBe(posts[0].key);
  });
});

describe("cart page", () => {
  it("asks guests to log in before checking out", async () => {
    useAuth.getState().signOut();
    renderAt("/cart");
    expect(await screen.findByText("Your cart (1 item)")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Log in to check out" }).getAttribute("href")).toBe("/login?next=%2Fcheckout");
    expect(screen.getByRole("link", { name: "Cart, 1 item" })).toBeTruthy();
  });
});
