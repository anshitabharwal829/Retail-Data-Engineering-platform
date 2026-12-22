import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { AppRoutes } from "@/App";
import { api } from "@/api/client";
import { useAuth } from "@/stores/auth";
import type { Role } from "@/types/auth";
import type { Address, AdminOrderList, Order } from "@/types/order";
import { preloadAdminPages } from "@/test/preload-admin";

const home: Address = { id: 5, label: "home", full_name: "Asha Rao", phone: "9876543210", address_line_1: "12 MG Road",
  address_line_2: null, city: "Bengaluru", state: "Karnataka", pincode: "560001", country: "India", is_default: true };

const order: Order = {
  order_number: "RH-20261222-0007", status: "shipped", payment_method: "cod", payment_status: "pending",
  subtotal: "600.00", discount_amount: "0.00", tax_amount: "91.53", shipping_amount: "0.00", total_amount: "600.00",
  currency: "INR", coupon_code: null, cancel_reason: null, notes: null, created_at: "2026-12-20T04:30:00Z",
  items: [], shipping_address: home, billing_address: home, can_cancel: false, can_return: false,
  history: [
    { from_status: null, to_status: "pending", notes: null, created_at: "2026-12-20T04:30:00Z" },
    { from_status: "pending", to_status: "confirmed", notes: null, created_at: "2026-12-20T04:30:01Z" },
    { from_status: "confirmed", to_status: "processing", notes: null, created_at: "2026-12-21T04:30:00Z" },
    { from_status: "processing", to_status: "shipped", notes: null, created_at: "2026-12-22T04:30:00Z" },
  ],
};

let gets: Record<string, unknown> = {};
let calls: { method: string; url: string; body: unknown }[] = [];

function signIn(role: Role) {
  useAuth.getState().signIn({ id: 1, email: "a@example.com", first_name: "A", last_name: "B", role, is_verified: true, created_at: "" }, "t");
}

beforeAll(() => preloadAdminPages(), 30_000);

beforeEach(() => {
  calls = [];
  vi.spyOn(api, "get").mockImplementation((async (url: string) => {
    if (url in gets) return { data: gets[url] };
    if (url === "/categories") return { data: [] };
    if (url === "/cart") return { data: { items: [], item_count: 0, coupon_code: null, coupon_error: null, can_checkout: false,
      totals: { subtotal: "0.00", discount: "0.00", tax: "0.00", shipping: "0.00", total: "0.00", free_shipping_remaining: "499.00" } } };
    throw Object.assign(new Error(url), { isAxiosError: true, response: { status: 404 } });
  }) as unknown as typeof api.get);
  vi.spyOn(api, "post").mockImplementation((async (url: string, body: unknown) => {
    if (url.startsWith("/events/")) return { data: { id: 1 } }; // page-view tracking
    calls.push({ method: "post", url, body });
    if (url.endsWith("/cancel")) return { data: { ...order, status: "cancelled", can_cancel: false, history: [...order.history.slice(0, 2), { from_status: "confirmed", to_status: "cancelled", notes: "changed my mind", created_at: "2026-12-22T05:00:00Z" }] } };
    if (url.endsWith("/bulk-status")) return { data: { results: [{ order_number: "RH-1", ok: true, error: null }, { order_number: "RH-2", ok: false, error: "An order that is delivered cannot become shipped." }] } };
    return { data: {} };
  }) as unknown as typeof api.post);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  gets = {};
});

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}><AppRoutes /></MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("customer order page", () => {
  it("shows how far the order has got, in IST", async () => {
    signIn("customer");
    gets["/orders/RH-20261222-0007"] = order;
    renderAt("/orders/RH-20261222-0007");
    const steps = within(await screen.findByRole("list", { name: "Order progress" })).getAllByRole("listitem");
    expect(steps.map((s) => s.textContent)).toEqual([
      expect.stringContaining("Confirmed (done)"),
      expect.stringContaining("Processing (done)"),
      expect.stringMatching(/Shipped \(done\).*10:00/),
      "Delivered (not yet)",
    ]);
    expect(screen.queryByRole("button", { name: "Cancel order" })).toBeNull();
  });

  it("cancels with a reason", async () => {
    signIn("customer");
    gets["/orders/RH-20261222-0007"] = { ...order, status: "confirmed", can_cancel: true, history: order.history.slice(0, 2) };
    renderAt("/orders/RH-20261222-0007");
    fireEvent.click(await screen.findByRole("button", { name: "Cancel order" }));
    fireEvent.change(screen.getByLabelText("Reason (optional)"), { target: { value: "changed my mind" } });
    fireEvent.click(screen.getByRole("button", { name: "Yes, cancel it" }));
    await waitFor(() => {
      const steps = within(screen.getByRole("list", { name: "Order progress" })).getAllByRole("listitem");
      expect(steps.at(-1)?.textContent).toContain("Cancelled (done)");
    });
    expect(screen.queryByRole("button", { name: "Cancel order" })).toBeNull();
    expect(calls[0]).toMatchObject({ url: "/orders/RH-20261222-0007/cancel", body: { reason: "changed my mind" } });
  });
});

describe("admin orders", () => {
  const list: AdminOrderList = {
    total: 2,
    status_counts: { confirmed: 1, delivered: 1 },
    items: ["RH-1", "RH-2"].map((n, i) => ({
      order_number: n, customer_email: "c@example.com", customer_name: "Charu C", status: i ? "delivered" : "confirmed",
      payment_method: "cod", payment_status: "pending", total_amount: "100.00", item_count: 1, created_at: "2026-12-22T04:30:00Z",
    })),
  };

  it("keeps customers out", async () => {
    signIn("customer");
    renderAt("/admin/orders");
    expect(await screen.findByText("Access denied")).toBeTruthy();
  });

  it("updates several orders and reports the ones that could not change", async () => {
    signIn("admin");
    gets["/admin/orders"] = list;
    renderAt("/admin/orders");
    expect(await screen.findByRole("tab", { name: "All (2)" })).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox", { name: "Select all orders on this page" }));
    expect(screen.getByText("2 selected")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Move to"), { target: { value: "shipped" } });
    fireEvent.click(screen.getByRole("button", { name: "Apply" }));
    expect(await screen.findByText("1 updated, 1 not changed.")).toBeTruthy();
    expect(screen.getByText(/RH-2: An order that is delivered cannot become shipped/)).toBeTruthy();
    expect(calls[0]).toMatchObject({ url: "/admin/orders/bulk-status", body: { order_numbers: ["RH-1", "RH-2"], status: "shipped" } });
  });
});
