import { expect, test } from "@playwright/test";

test("home page shows live numbers and navigates to the dashboard without a reload", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.getByText("Orders analysed")).toBeVisible();
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Analytics" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(page.getByRole("heading", { name: /E-Commerce Orders Dashboard/i })).toBeVisible();
  await expect(page.getByText("₹").first()).toBeVisible();
});

test("dashboard year filter changes the data", async ({ page }) => {
  await page.goto("/dashboard");
  const sales = page.locator(".kpis .stat").first();
  await expect(sales).toContainText("₹");
  const before = await sales.innerText();
  await page.getByRole("button", { name: "2025" }).click();
  await expect(page.getByRole("button", { name: "2025" })).toHaveAttribute("aria-pressed", "true");
  await expect.poll(async () => sales.innerText()).not.toBe(before);
});

test("API docs and health endpoints respond, with security headers", async ({ request }) => {
  const health = await request.get("/api/health");
  expect(health.ok()).toBeTruthy();
  expect((await health.json()).datasets_ok).toBe(true);
  expect(health.headers()["x-content-type-options"]).toBe("nosniff");
  expect((await request.get("/docs")).ok()).toBeTruthy();
  expect((await request.get("/api/dashboard")).status()).toBe(422); // year is required
});

test("customer can add to cart and check out in the store", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Start shopping" }).click();
  await expect(page).toHaveURL(/\/store\/$/);
  await page.getByRole("button", { name: "Add to cart" }).first().click();
  await expect(page.getByRole("heading", { name: "Your cart" })).toBeVisible();
  await page.getByRole("link", { name: "Checkout" }).click();
  await page.getByLabel("Full name").fill("Test Shopper");
  await page.getByLabel("Email").fill("shopper@example.com");
  await page.getByLabel("City").fill("Pune");
  await page.getByRole("button", { name: /^Pay ₹/ }).click();
  await expect(page.getByRole("heading", { name: /order is confirmed/i })).toBeVisible();
  // the shared header is present on store pages too
  await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
});

test("unknown store page shows the styled 404", async ({ page }) => {
  const res = await page.goto("/store/nope");
  expect(res?.status()).toBe(404);
  await expect(page.getByText("Page not found.")).toBeVisible();
});

for (const path of ["/", "/dashboard", "/how-it-works", "/store/"]) {
  test(`no console errors or CSP violations on ${path}`, async ({ page }) => {
    const problems: string[] = [];
    page.on("console", (m) => { if (m.type() === "error") problems.push(m.text()); });
    page.on("pageerror", (e) => problems.push(String(e)));
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    expect(problems).toEqual([]);
  });
}
