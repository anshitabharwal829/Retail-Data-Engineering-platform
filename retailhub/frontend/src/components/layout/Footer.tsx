import { RotateCcw, ShieldCheck, Truck, Wallet } from "lucide-react";
import { Link } from "react-router";

import { Logo } from "./Logo";

const PROMISES = [
  { icon: Truck, title: "Free delivery", text: "On orders of ₹499 and above" },
  { icon: RotateCcw, title: "7-day returns", text: "Return within a week of delivery" },
  { icon: Wallet, title: "Cash on delivery", text: "Or pay by UPI, card or wallet" },
  { icon: ShieldCheck, title: "Secure checkout", text: "Prices include 18% GST" },
];

export function Footer() {
  return (
    <footer className="mt-20 bg-brand-950 text-slate-300">
      <div className="border-b border-white/10">
        <ul className="mx-auto grid max-w-7xl grid-cols-2 gap-6 px-4 py-8 sm:px-6 lg:grid-cols-4">
          {PROMISES.map(({ icon: Icon, title, text }) => (
            <li key={title} className="flex items-start gap-3">
              <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-white/10 text-accent">
                <Icon className="size-5" aria-hidden />
              </span>
              <span>
                <span className="block text-sm font-semibold text-white">{title}</span>
                <span className="text-xs">{text}</span>
              </span>
            </li>
          ))}
        </ul>
      </div>
      <div className="mx-auto flex max-w-7xl flex-col gap-6 px-4 py-10 sm:flex-row sm:items-start sm:justify-between sm:px-6">
        <div className="max-w-xs">
          <Logo light />
          <p className="mt-3 text-sm">A learning project: a full e-commerce store running locally, with made-up products and brands.</p>
        </div>
        <nav aria-label="Footer" className="grid grid-cols-2 gap-x-12 gap-y-2 text-sm">
          <Link to="/products" className="hover:text-white">All products</Link>
          <Link to="/account/orders" className="hover:text-white">My orders</Link>
          <Link to="/products?on_sale=1" className="hover:text-white">Deals</Link>
          <Link to="/account" className="hover:text-white">My account</Link>
          <Link to="/products?featured=1" className="hover:text-white">Featured</Link>
          <Link to="/cart" className="hover:text-white">Cart</Link>
        </nav>
      </div>
      <p className="border-t border-white/10 py-4 text-center text-xs text-slate-400">© {new Date().getFullYear()} RetailHub · demo store, no real orders</p>
    </footer>
  );
}
