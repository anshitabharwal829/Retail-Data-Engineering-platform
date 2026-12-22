import { ShoppingBag } from "lucide-react";
import type { ReactNode } from "react";

/** The shared frame for log-in, sign-up and password pages. */
export function AuthCard({ title, subtitle, children }: { title: string; subtitle?: string; children: ReactNode }) {
  return (
    <div className="relative mx-auto max-w-md py-6">
      <div aria-hidden className="absolute -top-10 left-1/2 -z-10 size-72 -translate-x-1/2 rounded-full bg-brand-200/50 blur-3xl" />
      <div className="rounded-3xl border border-border/70 bg-white p-8 shadow-lift sm:p-10">
        <span className="grid size-12 place-items-center rounded-2xl bg-gradient-to-br from-brand-600 to-brand-900 text-white shadow-md">
          <ShoppingBag className="size-6" aria-hidden />
        </span>
        <h1 className="mt-5 text-2xl font-bold text-ink">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-muted-foreground">{subtitle}</p>}
        <div className="mt-7">{children}</div>
      </div>
    </div>
  );
}
