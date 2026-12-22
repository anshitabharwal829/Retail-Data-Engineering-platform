import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AppRoutes } from "@/App";
import { api } from "@/api/client";
import { useAuth } from "@/stores/auth";
import type { ProductDetail } from "@/types/catalog";
import type { Notification, Review, ReviewPage, WishlistItem } from "@/types/engagement";

const emptyCart = { items: [], item_count: 0, coupon_code: null, coupon_error: null, can_checkout: false,
  totals: { subtotal: "0.00", discount: "0.00", tax: "0.00", shipping: "0.00", total: "0.00", free_shipping_remaining: "499.00" } };

const product: ProductDetail = {
  id: 1, slug: "novel", name: "Novel", brand: "Inkwell", category: { name: "Books", slug: "books" },
  price: "300.00", regular_price: "300.00", discount_percent: 0, image_url: null, in_stock: true, is_featured: false,
  rating_average: "4.33", rating_count: 3,
  sku: "B1", description: null, short_description: null, tags: [], weight_grams: null, sale_ends_at: null,
  images: [], breadcrumbs: [{ name: "Books", slug: "books" }],
  variants: [{ id: 7, sku: "B1-1", name: "Standard", attributes: {}, price: "300.00", regular_price: "300.00", stock_status: "in_stock", stock_left: null }],
};

function review(extra: Partial<Review>): Review {
  return { id: 1, rating: 5, title: "Loved it", body: "Read it in one sitting.", author: "Asha R.", is_verified_purchase: true,
    helpful_count: 0, voted_helpful: false, is_mine: false, created_at: "2026-12-20T10:00:00Z", updated_at: "2026-12-20T10:00:00Z", ...extra };
}

const reviewPage: ReviewPage = {
  summary: { average: "4.33", count: 3, distribution: { "5": 1, "4": 2, "3": 0, "2": 0, "1": 0 } },
  items: [review({ id: 1 }), review({ id: 2, rating: 4, title: null, author: "Ravi K." }), review({ id: 3, rating: 4, title: "Good" })],
  total: 3,
  viewer: { can_review: true, reason: null, my_review: null },
};

const notes: Notification[] = [
  { id: 9, type: "order_update", title: "Order shipped", message: "Order RH-1 is on its way.", is_read: false, link: "/orders/RH-1", created_at: new Date().toISOString() },
  { id: 8, type: "back_in_stock", title: "Back in stock", message: "Novel is back.", is_read: true, link: "/product/novel", created_at: "2026-12-01T10:00:00Z" },
];

const saved: WishlistItem = { id: 4, variant_id: 7, product_slug: "novel", product_name: "Novel", brand: "Inkwell", variant_name: "Standard",
  image_url: null, price: "300.00", regular_price: "300.00", discount_percent: 0, stock_status: "in_stock", added_at: "2026-12-20T10:00:00Z" };

let gets: { url: string; params?: Record<string, unknown> }[] = [];
let posts: string[] = [];
let wishlist: WishlistItem[] = [];

beforeEach(() => {
  gets = [];
  posts = [];
  wishlist = [];
  useAuth.getState().signIn({ id: 1, email: "a@example.com", first_name: "Asha", last_name: "Rao", role: "customer", is_verified: true, created_at: "" }, "t");
  vi.spyOn(api, "get").mockImplementation((async (url: string, config?: { params?: Record<string, unknown> }) => {
    gets.push({ url, params: config?.params });
    const data: Record<string, unknown> = {
      "/categories": [], "/cart": emptyCart, "/products/novel": product, "/products/novel/related": [],
      "/products/novel/reviews": reviewPage, "/me/wishlist": wishlist,
      "/me/notifications/unread-count": { unread_count: 1 },
      "/me/notifications": { items: notes, unread_count: 1, next_cursor: null },
    };
    if (!(url in data)) throw Object.assign(new Error(url), { isAxiosError: true, response: { status: 404 } });
    return { data: data[url] };
  }) as unknown as typeof api.get);
  vi.spyOn(api, "post").mockImplementation((async (url: string) => {
    posts.push(url);
    if (url === "/me/wishlist") {
      wishlist = [saved];
      return { data: wishlist };
    }
    if (url.endsWith("/move-to-cart")) return { data: { ...emptyCart, item_count: 1 } };
    return { data: {} };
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

describe("reviews on the product page", () => {
  it("shows the average, a star distribution that filters, and verified badges", async () => {
    renderAt("/product/novel");
    const chart = await screen.findByRole("list", { name: "Reviews by star rating" });
    const rows = within(chart).getAllByRole("button");
    expect(rows.map((r) => r.textContent)).toEqual(["5 ★ stars:1 review", "4 ★ stars:2 reviews", "3 ★ stars:0 reviews", "2 ★ stars:0 reviews", "1 ★ stars:0 reviews"]);
    expect(rows[2]).toHaveProperty("disabled", true); // nothing to filter to
    expect(screen.getAllByText("Verified purchase")).toHaveLength(3);

    fireEvent.click(rows[1]);
    await waitFor(() => expect(gets.at(-1)?.params).toMatchObject({ rating: 4 }));
    expect(rows[1].getAttribute("aria-pressed")).toBe("true");
  });

  it("lets a verified buyer open the review form", async () => {
    renderAt("/product/novel");
    fireEvent.click(await screen.findByRole("button", { name: /Write a review/ }));
    expect(screen.getByRole("form", { name: "Write a review" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Post review" }));
    expect(await screen.findByText("Choose a star rating.")).toBeTruthy();
  });

  it("saves the product to the wishlist with the heart button", async () => {
    renderAt("/product/novel");
    const heart = await screen.findByRole("button", { name: "Save to wishlist" });
    expect(heart.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(heart);
    await waitFor(() => expect(heart.getAttribute("aria-pressed")).toBe("true"));
    expect(posts).toContain("/me/wishlist");
  });
});

describe("notification bell", () => {
  it("shows the unread count and opens the latest notifications", async () => {
    renderAt("/products");
    const bell = await screen.findByRole("button", { name: "Notifications, 1 unread" });
    fireEvent.click(bell);
    const panel = await screen.findByRole("region", { name: "Notifications" });
    expect(await within(panel).findByText("Order shipped")).toBeTruthy();
    fireEvent.click(within(panel).getByRole("button", { name: /Mark all as read/ }));
    await waitFor(() => expect(posts).toContain("/me/notifications/read-all"));

    fireEvent.click(within(panel).getByText("Order shipped"));
    await waitFor(() => expect(posts).toContain("/me/notifications/9/read"));
  });
});

describe("wishlist page", () => {
  it("moves an item to the cart", async () => {
    wishlist = [saved];
    renderAt("/account/wishlist");
    fireEvent.click(await screen.findByRole("button", { name: /Move to cart/ }));
    await waitFor(() => expect(posts).toContain("/me/wishlist/4/move-to-cart"));
    expect(await screen.findByText("Moved to your cart")).toBeTruthy();
  });
});
