import { Hammer } from "lucide-react";

export default function Placeholder({ title }: { title: string }) {
  return (
    <section>
      <h1 className="text-3xl font-bold">{title}</h1>
      <div className="mt-6 flex items-center gap-4 rounded-2xl border border-dashed border-border bg-white p-8">
        <span className="grid size-12 place-items-center rounded-xl bg-accent-soft text-sale"><Hammer className="size-6" aria-hidden /></span>
        <p className="text-muted-foreground">Coming in a later phase.</p>
      </div>
    </section>
  );
}
