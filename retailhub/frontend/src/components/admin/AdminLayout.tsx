import { LayoutDashboard, type LucideIcon, Package, Shield } from "lucide-react";
import { NavLink, Outlet } from "react-router";

import { cn } from "@/lib/utils";

const LINKS: { to: string; label: string; end: boolean; icon: LucideIcon }[] = [
  { to: "/admin", label: "Dashboard", end: true, icon: LayoutDashboard },
  { to: "/admin/orders", label: "Orders", end: false, icon: Package },
];

export function AdminLayout() {
  return (
    <div className="grid gap-8 md:grid-cols-[220px_1fr]">
      <nav aria-label="Admin" className="md:sticky md:top-36 md:self-start">
        <div className="rounded-2xl border border-border/70 bg-white p-3 shadow-card">
          <p className="mb-2 flex items-center gap-2 px-3 pt-1 text-xs font-bold uppercase tracking-wider text-slate-500">
            <Shield className="size-3.5 text-brand" aria-hidden /> Admin
          </p>
          <ul className="flex gap-1 md:grid">
            {LINKS.map(({ to, label, end, icon: Icon }) => (
              <li key={to}>
                <NavLink
                  to={to}
                  end={end}
                  className={({ isActive }) =>
                    cn(
                      "flex items-center gap-2.5 rounded-xl px-3 py-2.5 text-sm font-medium text-slate-600 transition-colors hover:bg-brand-50 hover:text-brand-800",
                      isActive && "bg-brand text-white shadow-sm hover:bg-brand hover:text-white",
                    )
                  }
                >
                  <Icon className="size-4" aria-hidden /> {label}
                </NavLink>
              </li>
            ))}
          </ul>
        </div>
      </nav>
      <div className="min-w-0">
        <Outlet />
      </div>
    </div>
  );
}
