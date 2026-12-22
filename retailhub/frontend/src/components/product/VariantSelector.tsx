import { optionGroups, optionState, type Selection } from "@/lib/variants";
import { cn } from "@/lib/utils";
import type { Variant } from "@/types/catalog";

interface Props {
  variants: Variant[];
  selection: Selection;
  onChoose: (name: string, value: string) => void;
}

const label = (name: string) => name.charAt(0).toUpperCase() + name.slice(1);

export function VariantSelector({ variants, selection, onChoose }: Props) {
  return (
    <div className="grid gap-4">
      {optionGroups(variants).map((group) => (
        <fieldset key={group.name}>
          <legend className="mb-2 text-sm font-medium">
            {label(group.name)}: <span className="font-normal">{selection[group.name]}</span>
          </legend>
          <div className="flex flex-wrap gap-2">
            {group.values.map((value) => {
              const state = optionState(variants, selection, group.name, value);
              const selected = selection[group.name] === value;
              return (
                <button
                  key={value}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => onChoose(group.name, value)}
                  title={state === "sold-out" ? "Out of stock" : state === "unavailable" ? "Not available with your other choices" : undefined}
                  className={cn(
                    "min-w-12 rounded-md border px-3 py-2 text-sm focus-visible:outline-2 focus-visible:outline-brand",
                    selected ? "border-brand bg-brand/5 font-medium" : "border-border hover:border-neutral-400",
                    state !== "available" && "text-muted-foreground",
                    state === "sold-out" && "line-through",
                    state === "unavailable" && "border-dashed",
                  )}
                >
                  {value}
                  {state === "sold-out" && <span className="sr-only"> (out of stock)</span>}
                </button>
              );
            })}
          </div>
        </fieldset>
      ))}
    </div>
  );
}
