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
    <div className="grid gap-5">
      {optionGroups(variants).map((group) => (
        <fieldset key={group.name}>
          <legend className="mb-2.5 text-sm font-semibold text-ink">
            {label(group.name)}: <span className="font-normal text-muted-foreground">{selection[group.name]}</span>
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
                    "min-w-14 rounded-full border px-4 py-2 text-sm font-medium transition-all duration-150",
                    selected
                      ? "border-brand bg-brand text-white shadow-md shadow-brand/25"
                      : "border-border bg-white text-ink hover:border-brand-300 hover:bg-brand-50",
                    !selected && state !== "available" && "text-slate-400",
                    state === "sold-out" && "line-through decoration-slate-400",
                    state === "unavailable" && !selected && "border-dashed",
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
