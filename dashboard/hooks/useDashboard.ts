"use client";

import { useCallback, useEffect, useState } from "react";
import { fetchDashboard } from "@/lib/mockData";
import type { DashboardData, LoadStatus, Year } from "@/lib/types";

export interface DashboardState {
  status: LoadStatus;
  data: DashboardData | null;
  error: string | null;
  retry: () => void;
}

export function useDashboard(year: Year, country: string): DashboardState {
  const [status, setStatus] = useState<LoadStatus>("loading");
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    const mode = new URLSearchParams(window.location.search).get("state");
    setStatus("loading");
    fetchDashboard(year, country, mode)
      .then((d) => {
        if (cancelled) return;
        setData(d);
        setError(null);
        setStatus(d.months.length === 0 ? "empty" : "ready");
      })
      .catch((e: unknown) => {
        if (cancelled) return;
        setError(e instanceof Error ? e.message : "Something went wrong.");
        setStatus("error");
      });
    return () => {
      cancelled = true;
    };
  }, [year, country, attempt]);

  const retry = useCallback(() => setAttempt((a) => a + 1), []);
  return { status, data, error, retry };
}
