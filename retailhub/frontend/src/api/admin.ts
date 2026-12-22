import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { AdminOrder, AdminOrderList, OrderStatus } from "@/types/order";

import { api } from "./client";

export function useAdminOrders(params: URLSearchParams) {
  return useQuery({
    queryKey: ["admin", "orders", params.toString()],
    queryFn: async () => (await api.get<AdminOrderList>("/admin/orders", { params })).data,
    placeholderData: keepPreviousData,
  });
}

export function useAdminOrder(orderNumber: string) {
  return useQuery({
    queryKey: ["admin", "order", orderNumber],
    queryFn: async () => (await api.get<AdminOrder>(`/admin/orders/${encodeURIComponent(orderNumber)}`)).data,
  });
}

export function useUpdateOrderStatus() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ orderNumber, status, notes }: { orderNumber: string; status: OrderStatus; notes?: string }) =>
      (await api.patch<AdminOrder>(`/admin/orders/${encodeURIComponent(orderNumber)}/status`, { status, notes: notes || null })).data,
    onSuccess: (order) => {
      client.setQueryData(["admin", "order", order.order_number], order);
      void client.invalidateQueries({ queryKey: ["admin", "orders"] });
    },
  });
}

export interface BulkResult {
  order_number: string;
  ok: boolean;
  error: string | null;
}

export function useBulkStatus() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (input: { order_numbers: string[]; status: OrderStatus; notes?: string }) =>
      (await api.post<{ results: BulkResult[] }>("/admin/orders/bulk-status", input)).data.results,
    onSettled: () => client.invalidateQueries({ queryKey: ["admin"] }),
  });
}
