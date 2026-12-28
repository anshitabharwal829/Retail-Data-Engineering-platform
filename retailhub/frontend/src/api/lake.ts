import { useQuery } from "@tanstack/react-query";

import type {
  DatasetRejections,
  LakeAlert,
  LakeCustomer,
  LakeDay,
  LakeMonth,
  LakePayments,
  LakeProduct,
  PipelineRunDetail,
  PipelineStatus,
} from "@/types/lake";

import { api } from "./client";

/** The lake changes only when the pipeline runs; the API caches for 5 minutes, so do we. */
const FIVE_MINUTES = 5 * 60 * 1000;

function useLakeQuery<T>(key: unknown[], url: string, params?: Record<string, unknown>) {
  return useQuery({
    queryKey: ["lake", ...key],
    queryFn: async () => (await api.get<T>(url, params ? { params } : undefined)).data,
    staleTime: FIVE_MINUTES,
  });
}

export const useLakeDaily = (days: number) => useLakeQuery<LakeDay[]>(["daily", days], "/analytics/revenue/daily", { days });
export const useLakeMonthly = () => useLakeQuery<LakeMonth[]>(["monthly"], "/analytics/revenue/monthly");
export const useLakeTopProducts = (by: "revenue" | "quantity" = "revenue", limit = 10) =>
  useLakeQuery<LakeProduct[]>(["products", by, limit], "/analytics/products/top", { by, limit });
export const useLakeTopCustomers = (limit = 10) => useLakeQuery<LakeCustomer[]>(["customers", limit], "/analytics/customers/top", { limit });
export const useLakePayments = () => useLakeQuery<LakePayments>(["payments"], "/analytics/payments/summary");
export const useLakeAlerts = () => useLakeQuery<LakeAlert[]>(["alerts"], "/analytics/inventory/alerts");
export const usePipelineStatus = () => useLakeQuery<PipelineStatus>(["pipeline", "status"], "/analytics/pipeline/status");
export const usePipelineRuns = (limit = 10) => useLakeQuery<PipelineRunDetail[]>(["pipeline", "runs", limit], "/analytics/pipeline/runs", { limit });
export const usePipelineRejections = () => useLakeQuery<DatasetRejections[]>(["pipeline", "rejections"], "/analytics/pipeline/rejections");
