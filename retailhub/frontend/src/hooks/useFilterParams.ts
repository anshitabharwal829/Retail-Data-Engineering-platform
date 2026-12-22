import { useSearchParams } from "react-router";

/** Filters live in the URL, so a filtered page can be shared and the Back button works. */
export function useFilterParams() {
  const [params, setParams] = useSearchParams();

  const filters = {
    brand: params.getAll("brand"),
    min_price: params.get("min_price") ?? "",
    max_price: params.get("max_price") ?? "",
    in_stock: params.get("in_stock") === "1",
    min_rating: params.get("min_rating") ?? "",
    sort: params.get("sort") ?? "",
  };

  function update(changes: Record<string, string | string[] | null>) {
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        for (const [key, value] of Object.entries(changes)) {
          next.delete(key);
          if (Array.isArray(value)) value.forEach((v) => next.append(key, v));
          else if (value) next.set(key, value);
        }
        next.delete("offset"); // any filter change starts again from the first page
        return next;
      },
      { replace: false },
    );
  }

  return { params, filters, update };
}
