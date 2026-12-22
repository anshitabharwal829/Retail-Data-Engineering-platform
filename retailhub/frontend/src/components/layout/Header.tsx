import { Link, useNavigate } from "react-router";

import { logout } from "@/api/auth";
import { useCart } from "@/api/cart";
import { Button } from "@/components/ui/button";
import { CategoryNav } from "./CategoryNav";
import { SearchBox } from "./SearchBox";
import { useAuth } from "@/stores/auth";

export function Header() {
  const { user, status } = useAuth();
  const navigate = useNavigate();
  const count = useCart().data?.item_count ?? 0;

  return (
    <header className="border-b border-border">
      <nav className="mx-auto flex h-16 max-w-6xl items-center gap-4 px-4" aria-label="Main">
        <Link to="/" className="text-lg font-bold text-brand">
          RetailHub
        </Link>
        <div className="mx-auto hidden flex-1 justify-center sm:flex">
          <SearchBox />
        </div>
        {user?.role === "admin" && <Link to="/admin" className="text-sm hover:underline">Admin</Link>}
        {(user?.role === "seller" || user?.role === "admin") && (
          <Link to="/seller" className="text-sm hover:underline">Seller</Link>
        )}
        <Link to="/cart" className="relative text-sm hover:underline" aria-label={`Cart, ${count} ${count === 1 ? "item" : "items"}`}>
          Cart
          {count > 0 && (
            <span aria-hidden className="absolute -right-4 -top-2 rounded-full bg-brand px-1.5 text-xs font-semibold text-white">
              {count}
            </span>
          )}
        </Link>
        {user ? (
          <>
            <Link to="/account" className="text-sm hover:underline">
              {user.first_name}
            </Link>
            <Button variant="outline" size="sm" onClick={() => logout().then(() => navigate("/"))}>
              Log out
            </Button>
          </>
        ) : (
          status !== "checking" && (
            <>
              <Button asChild variant="ghost" size="sm">
                <Link to="/login">Log in</Link>
              </Button>
              <Button asChild size="sm">
                <Link to="/register">Sign up</Link>
              </Button>
            </>
          )
        )}
      </nav>
      <div className="px-4 pb-3 sm:hidden">
        <SearchBox />
      </div>
      <CategoryNav />
    </header>
  );
}
