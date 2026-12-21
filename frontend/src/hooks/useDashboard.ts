import { useCallback, useEffect, useState } from "react";
import { fetchDashboard, fetchFilters } from "@/lib/api";
import type { DashboardData, Filters, LoadStatus, Year } from "@/lib/types";

export interface DashboardState {
  status: LoadStatus;
  data: DashboardData | null;
  error: string | null;
  filters: Filters | null;
  year: Year | null;
  country: string;
  setYear: (y: Year) => void;
  setCountry: (c: string) => void;
  retry: () => void;
}

/** Loads the available filters once, then the dashboard for the selected year/country. */
export function useDashboard(): DashboardState {
  const [filters, setFilters] = useState<Filters | null>(null);
  const [year, setYear] = useState<Year | null>(null);
  const [country, setCountry] = useState("All");
  const [status, setStatus] = useState<LoadStatus>("loading");
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setStatus("loading");
    (async () => {
      try {
        let f = filters;
        if (!f) {
          f = await fetchFilters();
          if (cancelled) return;
          setFilters(f);
        }
        if (f.years.length === 0) {
          setData(null);
          setStatus("empty");
          return;
        }
        const y = year ?? f.years[f.years.length - 1];
        if (year === null) setYear(y);
        const d = await fetchDashboard(y, country);
        if (cancelled) return;
        setData(d);
        setError(null);
        setStatus(d.empty ? "empty" : "ready");
      } catch (e: unknown) {
        if (cancelled) return;
        setError(e instanceof Error ? e.message : "Something went wrong.");
        setStatus("error");
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [year, country, attempt]);

  const retry = useCallback(() => setAttempt((a) => a + 1), []);
  return { status, data, error, filters, year, country, setYear, setCountry, retry };
}
