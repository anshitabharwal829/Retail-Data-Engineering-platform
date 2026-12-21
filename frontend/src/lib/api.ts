import type { DashboardData, Filters, Year } from "./types";

/** Thin client for the Python backend (proxied at /api in dev; see vite.config.ts). */
async function getJson<T>(path: string, params?: Record<string, string | number>): Promise<T> {
  const qs = params ? `?${new URLSearchParams(Object.entries(params).map(([k, v]) => [k, String(v)]))}` : "";
  let res: Response;
  try {
    res = await fetch(`/api${path}${qs}`);
  } catch {
    throw new Error("Cannot reach the analytics backend. Is it running on port 8013?");
  }
  if (!res.ok) {
    let detail =
      res.status === 502 || res.status === 504
        ? "Cannot reach the analytics backend. Is it running on port 8013?"
        : `Request failed (${res.status})`;
    try {
      const body = (await res.json()) as { detail?: string };
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      /* non-JSON error body */
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export const fetchFilters = (): Promise<Filters> => getJson<Filters>("/filters");

export const fetchDashboard = (year: Year, country: string): Promise<DashboardData> =>
  getJson<DashboardData>("/dashboard", country === "All" ? { year } : { year, country });
