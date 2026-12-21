import { render, screen, within } from "@testing-library/react";
import App from "./App";

beforeEach(() => {
  vi.spyOn(globalThis, "fetch").mockImplementation(async (url) =>
    String(url).includes("/api/site")
      ? new Response(JSON.stringify({ products: 1, categories: [], orders: 1, countries: 1, total_sales: 1, featured: [] }))
      : new Response(JSON.stringify({ detail: "down" }), { status: 503 }));
});

describe("App routing", () => {
  it("renders the shared header and footer on every page and marks the current one", () => {
    for (const [path, current] of [["/", "Home"], ["/how-it-works", "How it works"], ["/dashboard", "Analytics"]]) {
      window.history.pushState({}, "", path);
      const { unmount } = render(<App />);
      const nav = screen.getByRole("navigation", { name: "Main" });
      expect(within(nav).getByRole("link", { name: current })).toHaveAttribute("aria-current", "page");
      expect(screen.getByText(/No real payments/)).toBeInTheDocument();
      unmount();
    }
  });
  it("shows an error state with Retry when the analytics API fails", async () => {
    window.history.pushState({}, "", "/dashboard");
    render(<App />);
    expect((await screen.findAllByRole("button", { name: "Retry" })).length).toBeGreaterThan(0);
  });
});
