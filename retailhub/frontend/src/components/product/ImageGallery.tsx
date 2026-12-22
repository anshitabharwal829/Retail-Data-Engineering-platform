import { useState } from "react";

import { cn } from "@/lib/utils";

interface Props {
  images: { url: string; alt_text: string | null }[];
  name: string;
  badge?: React.ReactNode;
}

export function ImageGallery({ images, name, badge }: Props) {
  const [active, setActive] = useState(0);
  if (images.length === 0) return <div className="aspect-square rounded-3xl bg-muted" />;
  const current = images[Math.min(active, images.length - 1)];
  return (
    <div className="flex flex-col-reverse gap-3 sm:flex-row">
      {images.length > 1 && (
        <div className="flex gap-2 sm:flex-col">
          {images.map((image, i) => (
            <button
              key={image.url}
              type="button"
              onClick={() => setActive(i)}
              aria-label={`Show picture ${i + 1} of ${images.length}`}
              aria-pressed={i === active}
              className={cn(
                "size-16 overflow-hidden rounded-xl border-2 bg-white transition-all sm:size-20",
                i === active ? "border-brand shadow-md" : "border-transparent opacity-70 hover:opacity-100",
              )}
            >
              <img src={image.url} alt="" className="h-full w-full object-cover" />
            </button>
          ))}
        </div>
      )}
      <div className="group relative flex-1 overflow-hidden rounded-3xl border border-border/70 bg-white shadow-card">
        <img
          src={current.url}
          alt={current.alt_text ?? name}
          className="aspect-square w-full object-cover transition-transform duration-500 group-hover:scale-[1.03]"
        />
        {badge && <div className="absolute left-4 top-4">{badge}</div>}
      </div>
    </div>
  );
}
