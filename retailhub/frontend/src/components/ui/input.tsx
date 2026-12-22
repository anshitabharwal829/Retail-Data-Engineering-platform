import type { ComponentProps } from "react";

import { cn } from "@/lib/utils";

export const fieldClass =
  "h-11 w-full rounded-xl border border-border bg-white px-3.5 text-sm text-ink shadow-sm transition-colors placeholder:text-slate-400 hover:border-slate-300 focus-visible:border-brand-500 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-brand-100 aria-invalid:border-danger";

export function Input({ className, ...props }: ComponentProps<"input">) {
  return <input className={cn(fieldClass, className)} {...props} />;
}

export function Select({ className, ...props }: ComponentProps<"select">) {
  return <select className={cn(fieldClass, "cursor-pointer pr-8", className)} {...props} />;
}
