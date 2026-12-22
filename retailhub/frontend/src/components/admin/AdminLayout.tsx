import { NavLink, Outlet } from "react-router";

import { cn } from "@/lib/utils";

const LINKS = [
  { to: "/admin", label: "Dashboard", end: true },
  { to: "/admin/orders", label: "Orders", end: false },
];

export function AdminLayout() {
  return (
    <div className="grid gap-8 md:grid-cols-[180px_1fr]">
      <nav aria-label="Admin">
        <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Admin</p>
        <ul className="flex gap-2 md:grid md:gap-1">
          {LINKS.map((link) => (
            <li key={link.to}>
              <NavLink
                to={link.to}
                end={link.end}
                className={({ isActive }) =>
                  cn("block rounded-md px-3 py-2 text-sm hover:bg-muted", isActive && "bg-brand/10 font-semibold text-brand")
                }
              >
                {link.label}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
      <div className="min-w-0">
        <Outlet />
      </div>
    </div>
  );
}
