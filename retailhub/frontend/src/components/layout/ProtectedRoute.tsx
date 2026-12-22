import { Navigate, Outlet, useLocation } from "react-router";

import { useAuth } from "@/stores/auth";
import type { Role } from "@/types/auth";

/** Wrap routes that need a login, and optionally one of some roles. */
export function ProtectedRoute({ roles }: { roles?: Role[] }) {
  const { status, user } = useAuth();
  const location = useLocation();

  if (status === "checking") {
    return <p role="status" className="p-8 text-muted-foreground">Loading…</p>;
  }
  if (!user) {
    const next = location.pathname + location.search;
    return <Navigate to={`/login?next=${encodeURIComponent(next)}`} replace />;
  }
  if (roles && !roles.includes(user.role)) {
    return (
      <section className="mx-auto max-w-md p-8 text-center">
        <h1 className="text-xl font-semibold">Access denied</h1>
        <p className="mt-2 text-muted-foreground">Your account cannot open this page.</p>
      </section>
    );
  }
  return <Outlet />;
}
