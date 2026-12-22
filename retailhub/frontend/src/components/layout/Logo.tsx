import { ShoppingBag } from "lucide-react";
import { Link } from "react-router";

export function Logo({ to = "/", light = false }: { to?: string; light?: boolean }) {
  return (
    <Link to={to} className="flex shrink-0 items-center gap-2" aria-label="RetailHub home">
      <span className="grid size-9 place-items-center rounded-xl bg-gradient-to-br from-brand-600 to-brand-900 text-white shadow-sm">
        <ShoppingBag className="size-5" aria-hidden />
      </span>
      <span className={`text-lg font-extrabold tracking-tight ${light ? "text-white" : "text-ink"}`}>
        Retail<span className={light ? "text-accent" : "text-brand"}>Hub</span>
      </span>
    </Link>
  );
}
