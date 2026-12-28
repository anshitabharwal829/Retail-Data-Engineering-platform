import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { AppRoutes } from "@/App";
import { api } from "@/api/client";
import { formatCount, formatDuration, formatINR, formatINRWords, formatPercent } from "@/lib/format";
import { useAuth } from "@/stores/auth";
import { preloadAdminPages } from "@/test/preload-admin";
import type { LakeAlert, LakeCustomer, LakeDay, LakeMonth, LakePayments, LakeProduct, PipelineRunDetail, PipelineStatus } from "@/types/lake";

const emptyCart = { items: [], item_count: 0, coupon_code: null, coupon_error: null, can_checkout: false,
  totals: { subtotal: "0.00", discount: "0.00", tax: "0.00", shipping: "0.00", total: "0.00", free_shipping_remaining: "499.00" } };

const daily: LakeDay[] = [
  { date: "2026-11-06", revenue: 1000.5, orders: 2, items: 3, avg_order_value: 500.25 },
  { date: "2026-11-07", revenue: 247936.6, orders: 165, items: 285, avg_order_value: 1502.65 },
];
const monthly: LakeMonth[] = [
  { year: 2026, month: 10, revenue: 7122504.4, orders: 4066, items: 7613, avg_order_value: 1751.72, growth_pct: null },
  { year: 2026, month: 11, revenue: 14133606.12, orders: 8132, items: 15000, avg_order_value: 1738.02, growth_pct: 98.44 },
];
const products: LakeProduct[] = [{ product_id: 7, product_name: "Voltix Nova 5G Smartphone", category: "Mobiles", revenue: 1234567.0, quantity: 65, order_count: 60 }];
const customers: LakeCustomer[] = [{ customer_id: 3, customer_name: "Charu Customer", city: "Kolkata", total_spend: 245678.9, order_count: 41, avg_order_value: 5992.17, last_order_date: "2026-12-22" }];
const payments: LakePayments = {
  total: 13512, successful: 12395, failed: 168, success_rate: 0.9173, failure_rate: 0.0124,
  by_method: [{ method: "UPI", total: 6000, successful: 5600, failed: 60, success_rate: 0.9333, failure_rate: 0.01, amount: 1000000 }],
};
const alerts: LakeAlert[] = [
  { product_id: 1, variant_id: 1, sku: "RH-1-01", product_name: "Tulsi Green Tea", category: "Beverages", warehouse_id: "WH-001", stock_quantity: 0, alert_level: "OUT_OF_STOCK" },
  { product_id: 2, variant_id: 2, sku: "RH-2-01", product_name: "Onion Hand Wash", category: "Personal Care", warehouse_id: "WH-001", stock_quantity: 7, alert_level: "LOW" },
];
const run = {
  run_id: "20261228-104959-e0c16514", status: "SUCCESS", mode: "incremental", from_stage: "cleaning",
  started_at: "2026-12-28T10:49:59Z", finished_at: "2026-12-28T10:51:43Z", duration: 104.15, revenue: 21256110.52,
  records_processed: 1216942, rejected: 0, duplicates: 0, checks_passed: 18, checks_total: 18, warnings: [], error: null,
};
const status: PipelineStatus = { available: true, ...run };
const runs: PipelineRunDetail[] = [
  { ...run, stages: [{ stage: "cleaning", status: "SUCCESS", duration: 50, checks_passed: 9, checks_total: 9,
    datasets: { orders: { mode: "incremental", input: 10, valid: 10, rejected: 0, duplicates: 0 } } }] },
  { ...run, run_id: "20261227-090000-aaaa0000", status: "FAILED", error: "transformation failed in job transformation on dataset products", stages: [] },
];

let responses: Record<string, unknown>;
let failing: Set<string>;
let pending: Set<string>;

beforeAll(() => preloadAdminPages(), 30_000);
beforeAll(() => {
  globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as unknown as typeof ResizeObserver;
});

beforeEach(() => {
  failing = new Set();
  pending = new Set();
  responses = {
    "/categories": [], "/cart": emptyCart, "/me/notifications/unread-count": { unread_count: 0 },
    "/analytics/revenue/daily": daily, "/analytics/revenue/monthly": monthly, "/analytics/products/top": products,
    "/analytics/customers/top": customers, "/analytics/payments/summary": payments, "/analytics/inventory/alerts": alerts,
    "/analytics/pipeline/status": status, "/analytics/pipeline/runs": runs,
    "/analytics/pipeline/rejections": [{ dataset: "orders", input: 100, valid: 95, rejected: 3, duplicates: 2, by_rule: { R02: 2, R07: 1 } }],
  };
  useAuth.getState().signIn({ id: 1, email: "admin@example.com", first_name: "Admin", last_name: "A", role: "admin", is_verified: true, created_at: "" }, "t");
  vi.spyOn(api, "get").mockImplementation((async (url: string) => {
    if (pending.has(url)) return new Promise(() => {});
    if (failing.has(url)) throw Object.assign(new Error("Request failed"), { isAxiosError: true, response: { status: 500, data: { detail: "lake unreadable" } } });
    if (!(url in responses)) throw Object.assign(new Error(url), { isAxiosError: true, response: { status: 404 } });
    return { data: responses[url] };
  }) as unknown as typeof api.get);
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

describe("Indian number formatting", () => {
  it("groups rupees and counts in lakhs and crores", () => {
    expect(formatINR(21256110.52)).toBe("₹2,12,56,110.52");
    expect(formatINR(2125611.05)).toBe("₹21,25,611.05");
    expect(formatINR(1300)).toBe("₹1,300");
    expect(formatCount(1162119)).toBe("11,62,119");
    expect(formatINRWords(21256110.52)).toBe("₹2.13 crore");
    expect(formatINRWords(2125611.05)).toBe("₹21.26 lakh");
    expect(formatINRWords(999)).toBe("₹999");
    expect(formatPercent(0.9173)).toBe("91.73%");
    expect(formatPercent(null)).toBe("–");
    expect(formatDuration(104.15)).toBe("1 min 44 s");
  });
});

describe("data platform dashboard", () => {
  it("renders while everything is still loading", async () => {
    for (const url of Object.keys(responses)) if (url.startsWith("/analytics")) pending.add(url);
    renderAt("/admin/data-platform");
    expect(await screen.findByRole("heading", { name: "Data platform" })).toBeTruthy();
    expect(screen.getByRole("status", { name: "Loading key metrics" })).toBeTruthy();
    expect(screen.getByRole("status", { name: "Loading inventory alerts" })).toBeTruthy();
  });

  it("shows the lake's numbers in rupees, the Indian way", async () => {
    renderAt("/admin/data-platform");
    const revenue = await screen.findByText("Total revenue");
    expect(within(revenue.parentElement!).getByText("₹2,12,56,110.52")).toBeTruthy(); // Oct + Nov
    expect(screen.getByText("12,198")).toBeTruthy(); // total orders
    expect(screen.getByText("+98% vs November vs October")).toBeTruthy();
    expect(within(screen.getByText("Payment success rate").parentElement!).getByText("91.73%")).toBeTruthy()
    expect(screen.getByText("Charu Customer")).toBeTruthy();
    expect(screen.getByText("₹2,45,678.90")).toBeTruthy();
    expect(screen.getByText("Out of stock")).toBeTruthy();
    expect(screen.getByText("7 left")).toBeTruthy();
    const pipeline = screen.getByText("Pipeline status").closest("section")!;
    expect(within(pipeline).getByText("20261228-104959-e0c16514")).toBeTruthy();
    expect(within(pipeline).getByText("18/18")).toBeTruthy();
    expect(within(pipeline).getByText("12,16,942")).toBeTruthy(); // records processed
    fireEvent.click(screen.getByRole("button", { name: "monthly" }));
    expect(screen.getByRole("button", { name: "monthly" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("keeps the other sections when one API fails", async () => {
    failing.add("/analytics/customers/top");
    renderAt("/admin/data-platform");
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Could not load top 10 customers by spend");
    expect(within(alert).getByRole("button", { name: "Try again" })).toBeTruthy();
    expect(within((await screen.findByText("Total revenue")).parentElement!).getByText("₹2,12,56,110.52")).toBeTruthy(); // the rest still renders
    expect(screen.getByText("Out of stock")).toBeTruthy();
  });

  it("says when the pipeline has not run yet", async () => {
    responses["/analytics/revenue/monthly"] = [];
    responses["/analytics/inventory/alerts"] = [];
    responses["/analytics/pipeline/status"] = { available: false, message: "The pipeline has not run yet: python -m pipeline --all" };
    renderAt("/admin/data-platform");
    expect((await screen.findAllByText("No data yet: run the pipeline (python -m pipeline --all).")).length).toBeGreaterThan(0);
    expect(screen.getByText("No stock alerts: every shelf is above the threshold.")).toBeTruthy();
    expect(screen.getByText("The pipeline has not run yet: python -m pipeline --all")).toBeTruthy();
  });
});

describe("pipeline monitor", () => {
  it("lists recent runs and opens one to show its stages", async () => {
    renderAt("/admin/pipeline");
    const open = await screen.findByRole("button", { name: "20261228-104959-e0c16514" });
    expect(screen.getByText("FAILED")).toBeTruthy();
    expect(screen.getByText("R02 (unknown customer, product or order): 2 · R07 (bad or out-of-range timestamp): 1")).toBeTruthy();
    fireEvent.click(open);
    expect(open.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByText("input 10 · valid 10 · rejected 0 · duplicates 0")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "20261227-090000-aaaa0000" }));
    expect(screen.getByRole("alert").textContent).toContain("transformation failed in job transformation on dataset products");
  });
});
