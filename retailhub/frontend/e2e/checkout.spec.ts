import { expect, test } from "@playwright/test";

/** A new shopper signs up, finds a product, buys it with cash on delivery and sees it in their orders. */
test("register → browse → add to cart → checkout → order history", async ({ page }, testInfo) => {
  const email = `e2e-${testInfo.project.name}-${Date.now()}@example.com`;

  // Register
  await page.goto("/register");
  await page.getByLabel("First name").fill("Asha");
  await page.getByLabel("Last name").fill("Tester");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password (8+ characters)").fill("e2e-password-1");
  await page.getByLabel("Confirm password").fill("e2e-password-1");
  await page.getByRole("button", { name: "Sign up" }).click();
  await expect(page).toHaveURL("/");

  // Browse in-stock products and add the first one that can be bought
  await page.goto("/products?in_stock=1");
  const cards = page.locator("main article a");
  await expect(cards.first()).toBeVisible();
  const count = Math.min(await cards.count(), 6);
  let added = false;
  for (let i = 0; i < count && !added; i++) {
    await page.goto("/products?in_stock=1");
    await page.locator("main article a").nth(i).click();
    await expect(page).toHaveURL(/\/product\//);
    const add = page.getByRole("button", { name: "Add to cart" });
    await expect(add).toBeVisible();
    if (await add.isEnabled()) {
      await add.click();
      await expect(page.getByRole("button", { name: "Add to cart" })).toBeEnabled(); // the request finished
      added = true;
    }
  }
  expect(added, "an in-stock product could be added to the cart").toBe(true);

  // Cart → checkout
  await page.goto("/cart");
  await page.getByRole("link", { name: "Checkout" }).click();
  await expect(page).toHaveURL(/\/checkout/);

  // First order: the address form is open
  const form = page.getByRole("form", { name: "New address" });
  await form.getByLabel("Full name").fill("Asha Tester");
  await form.getByLabel("Mobile number").fill("98765 43210");
  await form.getByLabel("Address line 1").fill("12 MG Road");
  await form.getByLabel("City").fill("Pune");
  await form.getByLabel("State").selectOption("Maharashtra");
  await form.getByLabel("PIN code").fill("411001");
  await form.getByRole("button", { name: "Save address" }).click();

  const deliver = page.getByRole("button", { name: "Deliver here" });
  if (await deliver.isVisible().catch(() => false)) await deliver.click();
  await page.getByText("Cash on delivery").first().click();
  await page.getByRole("button", { name: /Place order/ }).click();

  // The order page, then the order history
  await expect(page.getByText("Thank you! Your order is placed.")).toBeVisible();
  const orderNumber = page.url().match(/orders\/(RH-\d{8}-\d+)/)?.[1];
  expect(orderNumber).toBeTruthy();
  await page.goto("/account/orders");
  await expect(page.getByText(orderNumber!)).toBeVisible();
});
