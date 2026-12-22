import { Loader2, ShieldAlert } from "lucide-react";
import { Navigate, Outlet, useLocation } from "react-router";

import { useAuth } from "@/stores/auth";
import type { Role } from "@/types/auth";

/** Wrap routes that need a login, and optionally one of some roles. */
export function ProtectedRoute({ roles }: { roles?: Role[] }) {
  const { status, user } = useAuth();
  const location = useLocation();

  if (status === "checking") {
    return (
      <p role="status" className="flex items-center justify-center gap-2 p-16 text-muted-foreground">
        <Loader2 className="size-5 animate-spin text-brand" aria-hidden /> Loading…
      </p>
    );
  }
  if (!user) {
    const next = location.pathname + location.search;
    return <Navigate to={`/login?next=${encodeURIComponent(next)}`} replace />;
  }
  if (roles && !roles.includes(user.role)) {
    return (
      <section className="mx-auto max-w-md p-12 text-center">
        <span className="mx-auto grid size-16 place-items-center rounded-full bg-red-50 text-danger"><ShieldAlert className="size-8" aria-hidden /></span>
        <h1 className="mt-5 text-2xl font-bold">Access denied</h1>
        <p className="mt-2 text-muted-foreground">Your account cannot open this page.</p>
      </section>
    );
  }
  return <Outlet />;
}
