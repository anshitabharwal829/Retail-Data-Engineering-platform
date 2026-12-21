import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Link, usePath } from "./router";

function Where() {
  return <p data-testid="path">{usePath()}</p>;
}

describe("router", () => {
  it("navigates in-app links without a page load", async () => {
    render(<><Link to="/dashboard">Analytics</Link><Where /></>);
    await userEvent.click(screen.getByRole("link", { name: "Analytics" }));
    expect(screen.getByTestId("path")).toHaveTextContent("/dashboard");
  });
  it("lets other targets (the store) load normally", async () => {
    render(<><Link to="/store/">Shop</Link><Where /></>);
    const click = vi.fn((e: Event) => e.defaultPrevented);
    document.addEventListener("click", click);
    await userEvent.click(screen.getByRole("link", { name: "Shop" }));
    expect(click).toHaveReturnedWith(false);
    expect(screen.getByTestId("path")).toHaveTextContent("/");
    document.removeEventListener("click", click);
  });
});
