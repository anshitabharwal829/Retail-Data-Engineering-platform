import { Heart, LayoutDashboard, LogOut, ShoppingCart, Store, User } from "lucide-react";
import { Link, useNavigate } from "react-router";

import { logout } from "@/api/auth";
import { useCart } from "@/api/cart";
import { NotificationBell } from "@/components/engagement/NotificationBell";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/stores/auth";

import { CategoryNav } from "./CategoryNav";
import { Logo } from "./Logo";
import { SearchBox } from "./SearchBox";

const iconLink =
  "relative flex items-center gap-1.5 rounded-xl px-2 py-2 sm:px-2.5 text-sm font-medium text-slate-700 transition-colors hover:bg-brand-50 hover:text-brand-800";

export function Header() {
  const { user, status } = useAuth();
  const navigate = useNavigate();
  const count = useCart().data?.item_count ?? 0;

  return (
    <header className="sticky top-0 z-40 border-b border-border/80 bg-white/85 backdrop-blur-lg supports-[backdrop-filter]:bg-white/75">
      <nav className="mx-auto flex h-16 max-w-7xl items-center gap-3 px-4 sm:gap-6 sm:px-6" aria-label="Main">
        <Logo />
        <div className="hidden flex-1 justify-center md:flex">
          <SearchBox />
        </div>
        <div className="ml-auto flex items-center sm:gap-1 md:ml-0">
          {user?.role === "admin" && (
            <Link to="/admin" className={iconLink}>
              <LayoutDashboard className="size-5" aria-hidden />
              <span className="hidden lg:inline">Admin</span>
              <span className="sr-only lg:hidden">Admin</span>
            </Link>
          )}
          {(user?.role === "seller" || user?.role === "admin") && (
            <Link to="/seller" className={`${iconLink} max-sm:hidden`}>
              <Store className="size-5" aria-hidden />
              <span className="hidden lg:inline">Seller</span>
              <span className="sr-only lg:hidden">Seller</span>
            </Link>
          )}
          {user && (
            <Link to="/account" className={iconLink}>
              <User className="size-5" aria-hidden />
              <span className="hidden max-w-24 truncate sm:inline">{user.first_name}</span>
              <span className="sr-only sm:hidden">{user.first_name}</span>
            </Link>
          )}
          {user && (
            <>
              <Link to="/account/wishlist" className={iconLink} aria-label="Wishlist" title="Wishlist">
                <Heart className="size-5" aria-hidden />
              </Link>
              <NotificationBell />
            </>
          )}
          <Link to="/cart" className={iconLink} aria-label={`Cart, ${count} ${count === 1 ? "item" : "items"}`}>
            <span className="relative">
              <ShoppingCart className="size-5" aria-hidden />
              {count > 0 && (
                <span
                  aria-hidden
                  className="absolute -right-2.5 -top-2.5 grid h-5 min-w-5 place-items-center rounded-full bg-accent px-1 text-[11px] font-bold text-accent-foreground ring-2 ring-white"
                >
                  {count > 99 ? "99+" : count}
                </span>
              )}
            </span>
            <span className="hidden lg:ml-1 lg:inline">Cart</span>
          </Link>
          {user ? (
            <Button variant="ghost" size="icon" title="Log out" aria-label="Log out" onClick={() => logout().then(() => navigate("/"))}>
              <LogOut />
            </Button>
          ) : (
            status !== "checking" && (
              <div className="ml-1 flex items-center gap-1">
                <Button asChild variant="ghost" size="sm" className="hidden sm:inline-flex">
                  <Link to="/login">Log in</Link>
                </Button>
                <Button asChild size="sm">
                  <Link to="/register">Sign up</Link>
                </Button>
              </div>
            )
          )}
        </div>
      </nav>
      <div className="px-4 pb-3 md:hidden">
        <SearchBox />
      </div>
      <CategoryNav />
    </header>
  );
}
