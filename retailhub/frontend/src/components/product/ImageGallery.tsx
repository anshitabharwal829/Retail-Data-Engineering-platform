import { useState } from "react";

import { cn } from "@/lib/utils";

interface Props {
  images: { url: string; alt_text: string | null }[];
  name: string;
}

export function ImageGallery({ images, name }: Props) {
  const [active, setActive] = useState(0);
  if (images.length === 0) return <div className="aspect-square rounded-lg bg-muted" />;
  const current = images[Math.min(active, images.length - 1)];
  return (
    <div>
      <img src={current.url} alt={current.alt_text ?? name} className="aspect-square w-full rounded-lg object-cover" />
      {images.length > 1 && (
        <div className="mt-3 flex gap-2">
          {images.map((image, i) => (
            <button
              key={image.url}
              type="button"
              onClick={() => setActive(i)}
              aria-label={`Show picture ${i + 1} of ${images.length}`}
              aria-pressed={i === active}
              className={cn(
                "h-16 w-16 overflow-hidden rounded-md border-2 focus-visible:outline-2 focus-visible:outline-brand",
                i === active ? "border-brand" : "border-transparent",
              )}
            >
              <img src={image.url} alt="" className="h-full w-full object-cover" />
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
