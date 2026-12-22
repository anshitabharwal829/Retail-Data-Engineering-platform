import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AppRoutes } from "@/App";
import { api } from "@/api/client";
import { useAuth } from "@/stores/auth";
import type { ProductDetail, ProductPage, ProductSummary, Variant } from "@/types/catalog";

const summary = (id: number, name: string, extra: Partial<ProductSummary> = {}): ProductSummary => ({
  id, slug: `p-${id}`, name, brand: "Voltix", category: { name: "Mobiles", slug: "electronics-mobiles" },
  price: "999.00", regular_price: "999.00", discount_percent: 0, image_url: null, in_stock: true,
  is_featured: false, ...extra,
});

const variant = (id: number, attributes: Record<string, string>, price: string, stock: Variant["stock_status"], left: number | null = null): Variant => ({
  id, sku: `V${id}`, name: Object.values(attributes).join(" / "), attributes, price, regular_price: price,
  stock_status: stock, stock_left: left,
});

const phone: ProductDetail = {
  ...summary(1, "Nova Phone", { price: "18999.00", regular_price: "18999.00" }),
  sku: "RH-1", description: "<script>alert(1)</script>", short_description: "A phone",
  tags: [], weight_grams: 500, sale_ends_at: null,
  images: [{ url: "/a.svg", alt_text: "front" }, { url: "/b.svg", alt_text: "back" }],
  breadcrumbs: [{ name: "Electronics", slug: "electronics" }, { name: "Mobiles", slug: "electronics-mobiles" }],
  variants: [
    variant(1, { color: "Black", storage: "128 GB" }, "18999.00", "out_of_stock"),
    variant(2, { color: "Blue", storage: "128 GB" }, "18999.00", "low_stock", 3),
    variant(3, { color: "Blue", storage: "256 GB" }, "21849.00", "in_stock"),
  ],
};

function mockApi(routes: Record<string, (params?: URLSearchParams) => unknown>) {
  const fake = async (url: string, config?: { params?: unknown }) => {
    const handler = routes[url];
    if (!handler) throw Object.assign(new Error(`no mock for ${url}`), { isAxiosError: true, response: { status: 404 } });
    return { data: handler(config?.params as URLSearchParams | undefined) };
  };
  vi.spyOn(api, "get").mockImplementation(fake as unknown as typeof api.get);
  // page-view tracking and search clicks
  vi.spyOn(api, "post").mockResolvedValue({ data: { id: 1 } });
}

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <AppRoutes />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("product page", () => {
  it("starts on a variant in stock and updates price and stock when you choose", async () => {
    useAuth.getState().signOut();
    mockApi({ "/products/p-1": () => phone, "/products/p-1/related": () => [], "/categories": () => [] });
    renderAt("/product/p-1");

    expect(await screen.findByRole("heading", { level: 1, name: "Nova Phone" })).toBeTruthy();
    expect(screen.getByText("Only 3 left")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Blue" }).getAttribute("aria-pressed")).toBe("true");

    fireEvent.click(screen.getByRole("button", { name: "256 GB" }));
    expect(screen.getByText("In stock")).toBeTruthy();
    expect(screen.getAllByText("₹21,849").length).toBeGreaterThan(0);

    // Black only exists as 128 GB and is sold out: choosing it jumps to that variant
    fireEvent.click(screen.getByRole("button", { name: /Black/ }));
    expect(screen.getByText("Out of stock")).toBeTruthy();
    expect(screen.getByRole("button", { name: /128 GB/ }).getAttribute("aria-pressed")).toBe("true");

    // Product text is shown as text, never run as HTML
    expect(screen.getByText("<script>alert(1)</script>")).toBeTruthy();
    const crumbs = screen.getByRole("navigation", { name: "Breadcrumb" });
    expect(within(crumbs).getByRole("link", { name: "Mobiles" }).getAttribute("href")).toBe("/category/electronics-mobiles");
  });

  it("shows not found for an unknown product", async () => {
    mockApi({ "/categories": () => [] });
    renderAt("/product/missing");
    expect(await screen.findByText("Page not found")).toBeTruthy();
  });
});

describe("catalogue page", () => {
  it("lists products, sends filters from the URL and loads the next page", async () => {
    const seen: string[] = [];
    mockApi({
      "/categories": () => [],
      "/products": (params) => {
        seen.push(params!.toString());
        const page: ProductPage = params!.get("cursor")
          ? { items: [summary(3, "Third")], next_cursor: null, brands: [] }
          : {
              items: [summary(1, "First", { discount_percent: 20, price: "800.00", regular_price: "1000.00" }), summary(2, "Second", { in_stock: false })],
              next_cursor: "abc",
              brands: [{ value: "Voltix", count: 3 }],
            };
        return page;
      },
    });
    renderAt("/products?brand=Voltix&in_stock=1&sort=price_asc");

    expect(await screen.findByText("First")).toBeTruthy();
    expect(seen[0]).toBe("brand=Voltix&in_stock=true&sort=price_asc");
    expect(screen.getByRole("checkbox", { name: /Voltix/ })).toHaveProperty("checked", true);
    expect(screen.getAllByText("20% off").length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    expect(await screen.findByText("Third")).toBeTruthy();
    expect(seen.at(-1)).toContain("cursor=abc");
    expect(screen.queryByRole("button", { name: "Load more" })).toBeNull();
  });
});
