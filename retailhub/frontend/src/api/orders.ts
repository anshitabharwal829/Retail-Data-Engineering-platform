import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { Address, AddressInput, Order, OrderSummary, PlaceOrderInput } from "@/types/order";

function useOrderAction(action: "cancel" | "return") {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ orderNumber, reason }: { orderNumber: string; reason?: string }) =>
      (await api.post<Order>(`/orders/${encodeURIComponent(orderNumber)}/${action}`, { reason })).data,
    onSuccess: (order) => {
      client.setQueryData(["orders", order.order_number], order);
      void client.invalidateQueries({ queryKey: ["orders", "list"] });
      void client.invalidateQueries({ queryKey: ["wallet"] });
    },
  });
}

export const useCancelOrder = () => useOrderAction("cancel");
export const useRequestReturn = () => useOrderAction("return");

import { api } from "./client";

export function useAddresses() {
  return useQuery({
    queryKey: ["addresses"],
    queryFn: async () => (await api.get<Address[]>("/me/addresses")).data,
  });
}

export function useAddAddress() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (input: AddressInput) => (await api.post<Address>("/me/addresses", input)).data,
    onSuccess: () => client.invalidateQueries({ queryKey: ["addresses"] }),
  });
}

export function useWallet() {
  return useQuery({
    queryKey: ["wallet"],
    queryFn: async () => (await api.get<{ balance: string }>("/me/wallet")).data,
  });
}

export function usePlaceOrder() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ input, key }: { input: PlaceOrderInput; key: string }) =>
      (await api.post<Order>("/orders", input, { headers: { "Idempotency-Key": key } })).data,
    onSettled: () => {
      // Stock, the cart and the wallet all change when an order is placed
      void client.invalidateQueries({ queryKey: ["cart"] });
      void client.invalidateQueries({ queryKey: ["wallet"] });
      void client.invalidateQueries({ queryKey: ["product"] });
      void client.invalidateQueries({ queryKey: ["orders"] });
    },
  });
}

export function useOrder(orderNumber: string) {
  return useQuery({
    queryKey: ["orders", orderNumber],
    queryFn: async () => (await api.get<Order>(`/orders/${encodeURIComponent(orderNumber)}`)).data,
  });
}

export function useOrders(limit = 10, offset = 0) {
  return useQuery({
    queryKey: ["orders", "list", limit, offset],
    queryFn: async () =>
      (await api.get<{ items: OrderSummary[]; total: number }>("/orders", { params: { limit, offset } })).data,
  });
}
