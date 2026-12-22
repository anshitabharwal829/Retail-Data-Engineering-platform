import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { AppRoutes } from "@/App";
import { api } from "@/api/client";
import { fromISTInput, parseAttributes, toISTInput } from "@/pages/admin/ProductEditor";
import { useAuth } from "@/stores/auth";
import { preloadAdminPages } from "@/test/preload-admin";
import type { Analytics, Coupon, CustomerDetail, Dashboard, ImportReport } from "@/types/admin";

const emptyCart = { items: [], item_count: 0, coupon_code: null, coupon_error: null, can_checkout: false,
  totals: { subtotal: "0.00", discount: "0.00", tax: "0.00", shipping: "0.00", total: "0.00", free_shipping_remaining: "499.00" } };

const totals = (orders: number, revenue: string, conv: number | null) => ({ orders, revenue, new_customers: 2, carts_started: 5, cart_conversion: conv });

const dashboard: Dashboard = {
  today: totals(4, "2400.00", 40),
  yesterday: totals(2, "3000.00", null),
  date_from: "2026-11-23",
  date_to: "2026-12-22",
  revenue_by_day: [{ date: "2026-12-21", orders: 2, revenue: "3000.00" }, { date: "2026-12-22", orders: 4, revenue: "2400.00" }],
  top_products: [{ product_id: 1, name: "Novel", slug: "novel", units: 6, revenue: "1800.00" }],
  status_counts: [{ status: "pending", count: 1 }, { status: "confirmed", count: 2 }, { status: "delivered", count: 3 }, { status: "cancelled", count: 0 }],
  low_stock: [{ variant_id: 7, sku: "B1-1", product_id: 1, product_name: "Novel", product_slug: "novel", variant_name: "Standard", stock: 0, threshold: 10 }],
  recent_orders: [{ order_number: "RH-20261222-0004", customer_name: "Asha Rao", status: "confirmed", payment_status: "pending", total_amount: "349.00", created_at: new Date().toISOString() }],
};

const customer: CustomerDetail = {
  id: 5, email: "buyer@example.com", first_name: "Ravi", last_name: "Kumar", phone: null, is_active: true,
  created_at: "2026-12-01T10:00:00Z", last_login_at: null, orders: 1, total_spent: "349.00", last_order_at: "2026-12-20T10:00:00Z",
  is_verified: false, wallet_balance: "0.00", addresses: 1,
  orders_list: [{ order_number: "RH-1", status: "delivered", payment_method: "cod", total_amount: "349.00", created_at: "2026-12-20T10:00:00Z" }],
  reviews: [],
  activity: [{ at: "2026-12-20T10:00:00Z", kind: "order", text: "Placed RH-1", link: "/admin/orders/RH-1" }],
};

let gets: { url: string; params?: Record<string, unknown> }[] = [];
let sent: { method: string; url: string; body: unknown; params?: unknown }[] = [];
let importReport: ImportReport;

beforeAll(() => preloadAdminPages(), 30_000);

beforeAll(() => {
  // Recharts measures its container; jsdom has no ResizeObserver
  globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as unknown as typeof ResizeObserver;
  // This jsdom has no Blob.text(); and a download link must not try to navigate
  Blob.prototype.text ??= function (this: Blob) {
    return new Promise<string>((resolve) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.readAsText(this);
    });
  };
  HTMLAnchorElement.prototype.click = () => {};
});

beforeEach(() => {
  gets = [];
  sent = [];
  importReport = { dry_run: true, products_created: 1, products_updated: 2, variants_created: 1, variants_updated: 3, errors: [] };
  useAuth.getState().signIn({ id: 1, email: "admin@example.com", first_name: "Admin", last_name: "A", role: "admin", is_verified: true, created_at: "" }, "t");
  vi.spyOn(api, "get").mockImplementation((async (url: string, config?: { params?: Record<string, unknown> }) => {
    gets.push({ url, params: config?.params });
    const data: Record<string, unknown> = {
      "/categories": [{ id: 3, name: "Books", slug: "books", description: null, image_url: null, children: [] }],
      "/cart": emptyCart,
      "/me/notifications/unread-count": { unread_count: 0 },
      "/admin/dashboard/stats": dashboard,
      "/admin/products": { items: [], total: 0 },
      "/admin/customers/5": customer,
      "/admin/coupons": [] as Coupon[],
      "/admin/analytics": analytics,
      "/admin/export": [{ name: "orders", columns: ["id", "order_number", "created_at"], date_fields: ["created_at", "updated_at"] }, { name: "order_sequences_x", columns: ["day"], date_fields: [] }],
    };
    if (url === "/admin/export/orders") {
      return { data: new Blob(["id\n"]), headers: { "content-disposition": 'attachment; filename="orders_2026-12-01_2026-12-22.csv"' } };
    }
    if (!(url in data)) throw Object.assign(new Error(url), { isAxiosError: true, response: { status: 404 } });
    return { data: data[url] };
  }) as unknown as typeof api.get);
  for (const method of ["post", "put", "patch"] as const) {
    vi.spyOn(api, method).mockImplementation((async (url: string, body?: unknown, config?: { params?: unknown }) => {
      sent.push({ method, url, body, params: config?.params });
      if (url === "/admin/import/products") return { data: { ...importReport, dry_run: (config?.params as { dry_run: boolean }).dry_run } };
      if (url === "/admin/customers/5") return { data: { ...customer, is_active: (body as { is_active: boolean }).is_active } };
      return { data: {} };
    }) as unknown as typeof api.post);
  }
  URL.createObjectURL = vi.fn(() => "blob:x");
  URL.revokeObjectURL = vi.fn();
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

const analytics: Analytics = {
  date_from: "2026-11-23", date_to: "2026-12-22",
  totals: { date: "", revenue: "5000.00", orders: 5 } as unknown as Analytics["totals"],
  sales_by_day: [{ date: "2026-12-21", revenue: "2000.00", orders: 2 }, { date: "2026-12-22", revenue: "3000.00", orders: 3 }],
  sales_by_category: [], sales_by_payment_method: [], top_products: [], customer_cohorts: [], coupons: [],
  cart_outcomes: { active: 1, converted: 17, abandoned: 3, merged: 0, recovered: 2, abandonment_rate: 15 },
  search: {
    searches: 1240, sessions: 800, zero_results: 248, zero_result_rate: 20, click_through_rate: 45.5, purchased: 62,
    search_to_purchase_rate: 5, top_queries: [{ query: "kurta", searches: 120, avg_results: 14.2, clicks: 60, click_through_rate: 50 }],
    zero_result_queries: [{ query: "iphone 15", searches: 31, last_searched: "2026-12-22T04:30:00Z" }],
  },
};

describe("analytics", () => {
  it("shows search quality and recovered carts", async () => {
    renderAt("/admin/analytics");
    expect(await screen.findByText("1,240")).toBeTruthy();
    expect(screen.getByText("45.5%")).toBeTruthy(); // click-through
    expect(screen.getByText("kurta")).toBeTruthy();
    expect(screen.getByText("iphone 15")).toBeTruthy();
    expect(screen.getByText("22 Dec 2026, 10:00 am")).toBeTruthy(); // IST
    expect(screen.getByText("Recovered (abandoned, then ordered)").nextElementSibling?.textContent).toBe("2");
  });
});

describe("admin dashboard", () => {
  it("compares today with yesterday and lists status, stock and recent orders", async () => {
    renderAt("/admin");
    expect((await screen.findAllByText("₹2,400")).length).toBeGreaterThan(0); // the tile (and the chart's table)
    expect(screen.getByText("+100% vs yesterday")).toBeTruthy(); // 4 orders vs 2
    expect(screen.getByText("-20% vs yesterday")).toBeTruthy(); // ₹2,400 vs ₹3,000

    const legend = screen.getByRole("list", { name: "Orders by status" });
    const rows = within(legend).getAllByRole("listitem").map((li) => li.textContent);
    expect(rows[0]).toBe("Awaiting350%"); // pending + confirmed, of 6
    expect(rows[3]).toBe("Delivered350%");

    expect(screen.getByText("Out of stock")).toBeTruthy();
    expect(screen.getByRole("link", { name: "RH-20261222-0004" }).getAttribute("href")).toBe("/admin/orders/RH-20261222-0004");
    expect(screen.getByRole("link", { name: "Products" })).toBeTruthy(); // the admin nav
  });
});

describe("product import", () => {
  it("checks the file first, and only then allows the import", async () => {
    renderAt("/admin/products");
    fireEvent.click(await screen.findByRole("button", { name: /Import CSV/ }));
    const importButton = screen.getByRole("button", { name: "Import" });
    expect(importButton).toHaveProperty("disabled", true);

    const file = new File(["product_sku,product_name\nB1,Novel\n"], "products.csv", { type: "text/csv" });
    fireEvent.change(document.getElementById("import-file")!, { target: { files: [file] } });
    const check = screen.getByRole("button", { name: "Check file" });
    await waitFor(() => expect(check).toHaveProperty("disabled", false)); // the file is read first
    fireEvent.click(check);
    expect(await screen.findByText(/The file looks good/)).toBeTruthy();
    expect(sent[0]).toMatchObject({ url: "/admin/import/products", params: { dry_run: true }, body: "product_sku,product_name\nB1,Novel\n" });

    fireEvent.click(importButton);
    expect(await screen.findByText(/Imported:/)).toBeTruthy();
    expect(sent[1]).toMatchObject({ params: { dry_run: false } });
  });

  it("shows every problem and keeps Import disabled", async () => {
    importReport = { ...importReport, errors: ["Line 2: unknown category 'x'", "Line 3: base_price must be a number"] };
    renderAt("/admin/products");
    fireEvent.click(await screen.findByRole("button", { name: /Import CSV/ }));
    fireEvent.change(document.getElementById("import-file")!, { target: { files: [new File(["a"], "p.csv")] } });
    const check = screen.getByRole("button", { name: "Check file" });
    await waitFor(() => expect(check).toHaveProperty("disabled", false));
    fireEvent.click(check);
    expect(await screen.findByText("2 problems found. Nothing was saved.")).toBeTruthy();
    expect(screen.getByText("Line 3: base_price must be a number")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Import" })).toHaveProperty("disabled", true);
  });
});

describe("customer detail", () => {
  it("asks before deactivating", async () => {
    renderAt("/admin/customers/5");
    fireEvent.click(await screen.findByRole("button", { name: "Deactivate account" }));
    const dialog = screen.getByRole("alertdialog");
    expect(dialog.textContent).toMatch(/signed out everywhere/);
    expect(sent).toHaveLength(0);
    fireEvent.click(within(dialog).getByRole("button", { name: "Deactivate" }));
    await waitFor(() => expect(sent[0]).toMatchObject({ method: "patch", url: "/admin/customers/5", body: { is_active: false } }));
    expect(await screen.findByRole("button", { name: "Reactivate account" })).toBeTruthy();
  });
});

describe("coupons", () => {
  it("creates a percentage coupon with a cap, limited to a category", async () => {
    renderAt("/admin/coupons");
    fireEvent.click(await screen.findByRole("button", { name: /New coupon/ }));
    fireEvent.change(screen.getByLabelText("Code"), { target: { value: "diwali10" } });
    fireEvent.change(screen.getByLabelText("Percent"), { target: { value: "10" } });
    fireEvent.change(screen.getByLabelText("Biggest discount (₹)"), { target: { value: "200" } });
    fireEvent.click(await screen.findByRole("checkbox", { name: "Books" }));
    fireEvent.click(screen.getByRole("button", { name: "Create coupon" }));
    await waitFor(() => expect(sent[0]?.url).toBe("/admin/coupons"));
    expect(sent[0].body).toMatchObject({
      code: "diwali10", discount_type: "percentage", discount_value: "10", max_discount_amount: "200",
      applicable_categories: [3], is_active: true, valid_from: null, usage_limit: null,
    });
  });
});

describe("reports", () => {
  it("downloads a table for a date range", async () => {
    renderAt("/admin/reports");
    await screen.findByRole("option", { name: "orders" });
    fireEvent.change(screen.getByLabelText("From"), { target: { value: "2026-12-01" } });
    fireEvent.change(screen.getByLabelText("To"), { target: { value: "2026-12-22" } });
    fireEvent.click(screen.getByRole("button", { name: /Download CSV/ }));
    expect(await screen.findByText("Downloaded orders_2026-12-01_2026-12-22.csv.")).toBeTruthy();
    expect(gets.find((g) => g.url === "/admin/export/orders")?.params).toEqual({ date_from: "2026-12-01", date_to: "2026-12-22", date_field: "created_at" });
  });

  it("refuses a range that ends before it starts", async () => {
    renderAt("/admin/reports");
    await screen.findByRole("option", { name: "orders" });
    fireEvent.change(screen.getByLabelText("From"), { target: { value: "2026-12-10" } });
    fireEvent.change(screen.getByLabelText("To"), { target: { value: "2026-12-01" } });
    fireEvent.click(screen.getByRole("button", { name: /Download CSV/ }));
    expect(await screen.findByText("The start date is after the end date.")).toBeTruthy();
    expect(gets.some((g) => g.url === "/admin/export/orders")).toBe(false);
  });
});

describe("editor helpers", () => {
  it("converts between UTC and IST date inputs", () => {
    expect(toISTInput("2026-12-22T04:30:00Z")).toBe("2026-12-22T10:00");
    expect(fromISTInput("2026-12-22T10:00")).toBe("2026-12-22T04:30:00.000Z");
    expect(fromISTInput("")).toBeNull();
  });

  it("reads variant attributes typed as text", () => {
    expect(parseAttributes("colour: Black, size: M,  , bad")).toEqual({ colour: "Black", size: "M" });
  });
});
