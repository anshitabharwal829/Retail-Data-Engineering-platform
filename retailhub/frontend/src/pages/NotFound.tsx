import { Compass } from "lucide-react";
import { Link } from "react-router";

import { Button } from "@/components/ui/button";

export default function NotFound() {
  return (
    <section className="mx-auto max-w-md py-16 text-center">
      <span className="mx-auto grid size-20 place-items-center rounded-full bg-brand-50 text-brand">
        <Compass className="size-9" aria-hidden />
      </span>
      <h1 className="mt-6 text-3xl font-bold">Page not found</h1>
      <p className="mt-2 text-muted-foreground">The page may have moved, or the link is wrong.</p>
      <Button asChild className="mt-8"><Link to="/">Go home</Link></Button>
    </section>
  );
}
