import { ChevronRight, Home } from "lucide-react";
import { Link } from "react-router";

import type { CategoryRef } from "@/types/catalog";

export function Breadcrumbs({ trail, current }: { trail: CategoryRef[]; current?: string }) {
  const sep = <ChevronRight className="size-3.5 text-slate-400" aria-hidden />;
  return (
    <nav aria-label="Breadcrumb" className="mb-6 text-sm text-muted-foreground">
      <ol className="flex flex-wrap items-center gap-1.5">
        <li>
          <Link to="/" className="flex items-center gap-1 hover:text-brand-700">
            <Home className="size-3.5" aria-hidden /> Home
          </Link>
        </li>
        {trail.map((c) => (
          <li key={c.slug} className="flex items-center gap-1.5">
            {sep}
            <Link to={`/category/${c.slug}`} className="hover:text-brand-700">{c.name}</Link>
          </li>
        ))}
        {current && (
          <li className="flex min-w-0 items-center gap-1.5">
            {sep}
            <span aria-current="page" className="truncate font-medium text-ink">{current}</span>
          </li>
        )}
      </ol>
    </nav>
  );
}
