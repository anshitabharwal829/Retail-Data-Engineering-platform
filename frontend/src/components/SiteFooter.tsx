import { Link } from "@/lib/router";

export function SiteFooter() {
  return (
    <footer className="sf">
      <div className="sf__in">
        <div className="sf__about">
          <strong>RetailHub</strong>
          <p>A retail platform built on a modern data stack: every order and event flows into a data lake and back out as live analytics.</p>
        </div>
        <div><h4>Explore</h4><Link to="/">Home</Link><a href="/store/">Shop</a><Link to="/dashboard">Analytics</Link></div>
        <div><h4>Platform</h4><Link to="/how-it-works">How it works</Link><a href="/docs">API docs</a><a href="/redoc">API reference</a></div>
        <div><h4>Shop</h4><a href="/store/?category=Electronics">Electronics</a><a href="/store/?category=Books">Books</a><a href="/store/cart">Cart</a></div>
      </div>
      <p className="sf__legal">© 2026 RetailHub. Fictional company and data for a data-engineering portfolio project. No real payments.</p>
    </footer>
  );
}
