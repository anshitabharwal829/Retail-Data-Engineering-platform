import { render, screen } from "@testing-library/react";
import HomePage from "./HomePage";

const site = {
  products: 191, categories: ["Books", "Toys"], orders: 3448, countries: 5, total_sales: 24_083_319.75,
  featured: [{ product_id: 1, product_name: "Yoga Mat 1", category: "Books", price: 2233.52 }],
};

describe("HomePage", () => {
  it("shows live numbers, categories and featured products from the API", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify(site)));
    render(<HomePage />);
    expect(await screen.findByText("191")).toBeInTheDocument();
    expect(screen.getByText("₹2.41Cr")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Books" })).toHaveAttribute("href", "/store/?category=Books");
    expect(screen.getByRole("link", { name: /Yoga Mat 1/ })).toHaveAttribute("href", "/store/product/1");
  });
  it("still renders the page when the API is down", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("offline"));
    render(<HomePage />);
    expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Start shopping" })).toHaveAttribute("href", "/store/");
  });
});
