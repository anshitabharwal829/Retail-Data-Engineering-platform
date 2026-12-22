import { NavLink } from "react-router";

import { useCategories } from "@/api/catalog";
import { cn } from "@/lib/utils";

const link = ({ isActive }: { isActive: boolean }) =>
  cn(
    "relative block py-2.5 text-sm font-medium text-slate-600 transition-colors hover:text-brand-700",
    "after:absolute after:inset-x-0 after:bottom-0 after:h-0.5 after:rounded-full after:bg-brand after:transition-transform after:duration-200",
    isActive ? "text-brand-800 after:scale-x-100" : "after:scale-x-0 hover:after:scale-x-100",
  );

export function CategoryNav() {
  const categories = useCategories();
  return (
    <nav aria-label="Categories" className="border-t border-border/60">
      <ul className="mx-auto flex max-w-7xl items-center gap-6 overflow-x-auto px-4 whitespace-nowrap [scrollbar-width:none] sm:px-6">
        {categories.data ? (
          <>
            <li><NavLink to="/products" className={link}>All products</NavLink></li>
            {categories.data.map((c) => (
              <li key={c.slug}>
                <NavLink to={`/category/${c.slug}`} className={link}>{c.name}</NavLink>
              </li>
            ))}
          </>
        ) : (
          <li className="h-[42px]" aria-hidden />
        )}
      </ul>
    </nav>
  );
}
