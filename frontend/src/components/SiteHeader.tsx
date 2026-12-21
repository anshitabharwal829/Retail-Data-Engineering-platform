import { Link, usePath } from "@/lib/router";

const NAV = [
  { label: "Home", to: "/" },
  { label: "Shop", to: "/store/" },
  { label: "Analytics", to: "/dashboard" },
  { label: "How it works", to: "/how-it-works" },
  { label: "API", to: "/docs" },
];

function Mark() {
  return (
    <svg className="sh__logo" viewBox="0 0 48 48" aria-hidden="true">
      <path d="M12 18h24l-2 20a3 3 0 0 1-3 3H17a3 3 0 0 1-3-3z" fill="#2a1250" stroke="#d946ef" strokeWidth="2" />
      <path d="M18 18v-3a6 6 0 0 1 12 0v3" fill="none" stroke="#a855f7" strokeWidth="2.4" strokeLinecap="round" />
      <path d="M19 29l4 4 7-8" fill="none" stroke="#f0abfc" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function SiteHeader() {
  const path = usePath();
  return (
    <header className="sh">
      <div className="sh__in">
        <Link to="/" className="sh__brand"><Mark /><span>Retail<b>Hub</b></span></Link>
        <nav aria-label="Main" className="sh__nav">
          {NAV.map((n) => (
            <Link key={n.label} to={n.to} aria-current={n.to === path ? "page" : undefined}>{n.label}</Link>
          ))}
        </nav>
        <div className="sh__actions">
          <a className="sh__cart" href="/store/cart">Cart</a>
          <a className="btn-solid" href="/store/">Shop now</a>
        </div>
      </div>
    </header>
  );
}
