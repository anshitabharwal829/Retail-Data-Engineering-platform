import { NavLink } from "react-router";

import { useCategories } from "@/api/catalog";
import { cn } from "@/lib/utils";

export function CategoryNav() {
  const categories = useCategories();
  if (!categories.data) return <div className="h-10" />;
  return (
    <nav aria-label="Categories" className="border-b border-border">
      <ul className="mx-auto flex h-10 max-w-6xl items-center gap-5 overflow-x-auto px-4 text-sm whitespace-nowrap">
        <li>
          <NavLink to="/products" className={({ isActive }) => cn("hover:text-brand", isActive && "font-semibold text-brand")}>
            All
          </NavLink>
        </li>
        {categories.data.map((c) => (
          <li key={c.slug}>
            <NavLink
              to={`/category/${c.slug}`}
              className={({ isActive }) => cn("hover:text-brand", isActive && "font-semibold text-brand")}
            >
              {c.name}
            </NavLink>
          </li>
        ))}
      </ul>
    </nav>
  );
}
