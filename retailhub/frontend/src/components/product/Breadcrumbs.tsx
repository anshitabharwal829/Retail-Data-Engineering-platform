import { Link } from "react-router";

import type { CategoryRef } from "@/types/catalog";

export function Breadcrumbs({ trail, current }: { trail: CategoryRef[]; current?: string }) {
  return (
    <nav aria-label="Breadcrumb" className="mb-4 text-sm text-muted-foreground">
      <ol className="flex flex-wrap items-center gap-1">
        <li><Link to="/" className="hover:underline">Home</Link></li>
        {trail.map((c) => (
          <li key={c.slug} className="flex items-center gap-1">
            <span aria-hidden>›</span>
            <Link to={`/category/${c.slug}`} className="hover:underline">{c.name}</Link>
          </li>
        ))}
        {current && (
          <li className="flex items-center gap-1">
            <span aria-hidden>›</span>
            <span aria-current="page" className="text-neutral-900">{current}</span>
          </li>
        )}
      </ol>
    </nav>
  );
}
