import { Link, useNavigate } from "react-router";

import { logout } from "@/api/auth";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/stores/auth";

export function Header() {
  const { user, status } = useAuth();
  const navigate = useNavigate();

  return (
    <header className="border-b border-border">
      <nav className="mx-auto flex h-16 max-w-6xl items-center gap-4 px-4" aria-label="Main">
        <Link to="/" className="mr-auto text-lg font-bold text-brand">
          RetailHub
        </Link>
        {user?.role === "admin" && <Link to="/admin" className="text-sm hover:underline">Admin</Link>}
        {(user?.role === "seller" || user?.role === "admin") && (
          <Link to="/seller" className="text-sm hover:underline">Seller</Link>
        )}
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
    </header>
  );
}
