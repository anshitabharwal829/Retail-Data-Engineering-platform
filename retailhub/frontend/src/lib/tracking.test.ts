import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "@/api/client";

import { classify, sessionId, trackSearchClick } from "./tracking";

describe("classify", () => {
  it.each([
    ["/", "", "home", null],
    ["/category/men-shirts", "", "category", "men-shirts"],
    ["/products", "?on_sale=1", "category", null],
    ["/product/cotton-kurta", "", "product", "cotton-kurta"],
    ["/search", "?q=red%20saree", "search", "red saree"],
    ["/cart", "", "cart", null],
    ["/checkout", "", "checkout", null],
    ["/account/orders", "", "other", "account/orders"],
  ])("%s%s is a %s page", (path, search, type, identifier) => {
    expect(classify(path, search)).toEqual({ page_type: type, page_identifier: identifier });
  });
});

describe("sessionId", () => {
  beforeEach(() => localStorage.clear());

  it("keeps the id while active and starts a new one after 30 idle minutes", () => {
    const start = 1_700_000_000_000;
    const first = sessionId(start);
    expect(first).toMatch(/^web-[0-9a-f]{24}$/);
    expect(sessionId(start + 29 * 60_000)).toBe(first); // activity moves the idle clock
    expect(sessionId(start + 58 * 60_000)).toBe(first);
    expect(sessionId(start + 89 * 60_000)).not.toBe(first);
  });

  it("is sent with every API call", async () => {
    const config = await (api.interceptors.request as unknown as { handlers: { fulfilled: (c: unknown) => unknown }[] })
      .handlers.reduce(async (c, h) => h.fulfilled(await c), Promise.resolve({ headers: {} } as unknown));
    expect((config as { headers: Record<string, string> }).headers["X-Session-Id"]).toMatch(/^web-/);
  });
});

describe("trackSearchClick", () => {
  afterEach(() => vi.restoreAllMocks());

  it("reports the opened product for a logged search only", () => {
    const post = vi.spyOn(api, "post").mockResolvedValue({ data: null });
    trackSearchClick(null, 5);
    expect(post).not.toHaveBeenCalled();
    trackSearchClick(42, 5);
    expect(post).toHaveBeenCalledWith("/events/search-click", expect.objectContaining({ search_id: 42, product_id: 5 }));
  });
});
