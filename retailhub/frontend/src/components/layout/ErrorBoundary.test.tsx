import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { Link, MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { RouteErrorBoundary } from "./ErrorBoundary";

let broken = true;
function Flaky() {
  if (broken) throw new Error("boom");
  return <p>Loaded fine</p>;
}

function Shell() {
  return (
    <>
      <nav>
        <Link to="/other">Other page</Link>
      </nav>
      <RouteErrorBoundary>
        <Routes>
          <Route path="/" element={<Flaky />} />
          <Route path="/other" element={<p>Other content</p>} />
        </Routes>
      </RouteErrorBoundary>
    </>
  );
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("RouteErrorBoundary", () => {
  it("keeps the rest of the app usable, resets on navigation and can retry", () => {
    vi.spyOn(console, "error").mockImplementation(() => {}); // React logs the caught error
    broken = true;
    render(<MemoryRouter initialEntries={["/"]}><Shell /></MemoryRouter>);
    expect(screen.getByRole("alert").textContent).toContain("This page hit a problem");
    expect(screen.getByRole("link", { name: "Other page" })).toBeTruthy(); // the navigation survived

    broken = false;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(screen.getByText("Loaded fine")).toBeTruthy();
  });

  it("clears the error when the visitor goes to another page", () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    broken = true;
    render(<MemoryRouter initialEntries={["/"]}><Shell /></MemoryRouter>);
    expect(screen.getByRole("alert")).toBeTruthy();
    fireEvent.click(screen.getByRole("link", { name: "Other page" }));
    expect(screen.getByText("Other content")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
