import { Bell, ChevronRight, Heart, MessageSquareText, Package, ShoppingCart, User } from "lucide-react";
import { Link } from "react-router";

import { useAuth } from "@/stores/auth";

export default function Account() {
  const user = useAuth((s) => s.user)!;
  return (
    <section className="grid gap-6">
      <div className="flex items-center gap-4 rounded-3xl bg-gradient-to-r from-brand-900 to-brand-600 p-6 text-white shadow-lift sm:p-8">
        <span className="grid size-14 place-items-center rounded-2xl bg-white/15 text-xl font-bold ring-1 ring-white/25">
          {user.first_name.charAt(0)}{user.last_name.charAt(0)}
        </span>
        <div>
          <h1 className="text-2xl font-bold">My account</h1>
          <p className="text-indigo-100">Hello, {user.first_name}!</p>
        </div>
      </div>
      <div className="grid gap-6 md:grid-cols-2">
        <div className="rounded-2xl border border-border/70 bg-white p-6 shadow-card">
          <h2 className="mb-4 flex items-center gap-2 font-bold"><User className="size-4 text-brand" aria-hidden /> Profile</h2>
          <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-3 text-sm">
            <dt className="text-muted-foreground">Name</dt>
            <dd className="font-medium">{user.first_name} {user.last_name}</dd>
            <dt className="text-muted-foreground">Email</dt>
            <dd className="font-medium">{user.email}</dd>
            <dt className="text-muted-foreground">Role</dt>
            <dd className="font-medium capitalize">{user.role}</dd>
          </dl>
        </div>
        <ul className="grid content-start gap-3">
          {[
            { to: "/account/orders", icon: Package, title: "My orders", text: "Track, cancel or return" },
            { to: "/account/wishlist", icon: Heart, title: "Wishlist", text: "Things you saved for later" },
            { to: "/account/reviews", icon: MessageSquareText, title: "My reviews", text: "What you said about your buys" },
            { to: "/account/notifications", icon: Bell, title: "Notifications", text: "Order and stock updates" },
            { to: "/cart", icon: ShoppingCart, title: "My cart", text: "Pick up where you left off" },
          ].map(({ to, icon: Icon, title, text }) => (
            <li key={to}>
              <Link to={to} className="group flex items-center gap-4 rounded-2xl border border-border/70 bg-white p-5 shadow-card transition-all hover:-translate-y-0.5 hover:border-brand-200 hover:shadow-lift">
                <span className="grid size-11 place-items-center rounded-xl bg-brand-50 text-brand"><Icon className="size-5" aria-hidden /></span>
                <span className="flex-1">
                  <span className="block font-semibold">{title}</span>
                  <span className="text-sm text-muted-foreground">{text}</span>
                </span>
                <ChevronRight className="size-5 text-slate-400 transition-transform group-hover:translate-x-1" aria-hidden />
              </Link>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
