import { type FormEvent, type KeyboardEvent, useEffect, useId, useState } from "react";
import { Search } from "lucide-react";
import { useLocation, useNavigate, useSearchParams } from "react-router";

import { useSearch } from "@/api/catalog";
import { useDebounced } from "@/hooks/useDebounced";
import { formatINR } from "@/lib/format";

/** Search field with suggestions, following the ARIA combobox pattern. */
export function SearchBox() {
  const navigate = useNavigate();
  const location = useLocation();
  const [params] = useSearchParams();
  const [text, setText] = useState(location.pathname === "/search" ? (params.get("q") ?? "") : "");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const listId = useId();
  const query = useDebounced(text.trim(), 200);
  const suggestions = useSearch({ q: query, limit: 5, suggest: true }, open && query.length >= 2);
  const items = query.length >= 2 ? (suggestions.data?.items ?? []) : [];

  useEffect(() => setActive(-1), [query]);
  useEffect(() => setOpen(false), [location]); // close after navigating

  function submit(event: FormEvent) {
    event.preventDefault();
    if (active >= 0 && items[active]) navigate(`/product/${items[active].slug}`);
    else if (text.trim()) navigate(`/search?q=${encodeURIComponent(text.trim())}`);
    setOpen(false);
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setOpen(true);
      setActive((i) => Math.min(i + 1, items.length - 1));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActive((i) => Math.max(i - 1, -1));
    } else if (event.key === "Escape") {
      setOpen(false);
    }
  }

  const showList = open && items.length > 0;

  return (
    <form role="search" onSubmit={submit} className="relative w-full max-w-xl">
      <Search aria-hidden className="pointer-events-none absolute left-4 top-1/2 size-4 -translate-y-1/2 text-slate-400" />
      <label htmlFor="site-search" className="sr-only">Search products</label>
      <input
        id="site-search"
        type="search"
        role="combobox"
        aria-expanded={showList}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={active >= 0 ? `${listId}-${active}` : undefined}
        autoComplete="off"
        placeholder="Search products, brands…"
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 150)}
        onKeyDown={onKeyDown}
        className="h-11 w-full rounded-full border border-transparent bg-muted pl-11 pr-4 text-sm transition-all placeholder:text-slate-400 hover:bg-slate-200/60 focus-visible:border-brand-400 focus-visible:bg-white focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-brand-100"
      />
      <ul
        id={listId}
        role="listbox"
        hidden={!showList}
        className="absolute inset-x-0 top-13 z-50 overflow-hidden rounded-2xl border border-border bg-white p-1.5 shadow-pop"
      >
        {items.map((item, i) => (
          <li
            key={item.id}
            id={`${listId}-${i}`}
            role="option"
            aria-selected={i === active}
            onMouseDown={(e) => e.preventDefault()} // keep focus so the click lands
            onClick={() => navigate(`/product/${item.slug}`)}
            className={`flex cursor-pointer items-center gap-3 rounded-xl px-3 py-2 text-sm transition-colors hover:bg-brand-50 ${i === active ? "bg-brand-50" : ""}`}
          >
            {item.image_url && <img src={item.image_url} alt="" className="size-10 rounded-lg object-cover" />}
            <span className="line-clamp-1 flex-1 font-medium">{item.name}</span>
            <span className="font-semibold text-brand-800">{formatINR(item.price)}</span>
          </li>
        ))}
      </ul>
    </form>
  );
}
