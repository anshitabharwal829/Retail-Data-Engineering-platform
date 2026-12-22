import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { afterEach, describe, expect, it } from "vitest";

import { useAuth } from "@/stores/auth";
import type { Role } from "@/types/auth";

import { ProtectedRoute } from "./ProtectedRoute";

function LoginProbe() {
  const location = useLocation();
  return <p>login page {location.search}</p>;
}

function renderAt(path: string, roles?: Role[]) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/login" element={<LoginProbe />} />
        <Route element={<ProtectedRoute roles={roles} />}>
          <Route path="/secret" element={<p>secret content</p>} />
        </Route>
      </Routes>
    </MemoryRouter>,
  );
}

function signInAs(role: Role) {
  useAuth.getState().signIn(
    { id: 1, email: "a@example.com", first_name: "A", last_name: "B", role, is_verified: true, created_at: "" },
    "token",
  );
}

afterEach(() => {
  cleanup();
  useAuth.setState({ status: "checking", user: null, accessToken: null });
});

describe("ProtectedRoute", () => {
  it("waits while the session is being restored", () => {
    renderAt("/secret");
    expect(screen.getByRole("status").textContent).toContain("Loading");
  });

  it("sends signed-out visitors to login and remembers where they were", () => {
    useAuth.getState().signOut();
    renderAt("/secret?tab=2");
    expect(screen.getByText(/login page/).textContent).toContain("next=%2Fsecret%3Ftab%3D2");
  });

  it("shows the page to a signed-in user", () => {
    signInAs("customer");
    renderAt("/secret");
    expect(screen.getByText("secret content")).toBeTruthy();
  });

  it("blocks a role that is not allowed", () => {
    signInAs("customer");
    renderAt("/secret", ["admin"]);
    expect(screen.getByText("Access denied")).toBeTruthy();
  });

  it("allows a listed role", () => {
    signInAs("seller");
    renderAt("/secret", ["seller", "admin"]);
    expect(screen.getByText("secret content")).toBeTruthy();
  });
});
