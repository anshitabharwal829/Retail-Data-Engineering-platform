import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useAuth } from "@/stores/auth";
import type { Cart } from "@/types/cart";

import { api } from "./client";

/** Guests and each user have their own cart, so the user is part of the key. */
export function useCartKey() {
  const userId = useAuth((s) => s.user?.id);
  return ["cart", userId ?? "guest"] as const;
}

export function useCart() {
  const key = useCartKey();
  const status = useAuth((s) => s.status);
  return useQuery({
    queryKey: key,
    queryFn: async () => (await api.get<Cart>("/cart")).data,
    // Wait for the session to be restored, or a signed-in user would see the guest cart
    enabled: status !== "checking",
  });
}

function useCartMutation<T>(request: (input: T) => Promise<Cart>) {
  const client = useQueryClient();
  const key = useCartKey();
  return useMutation({
    mutationFn: request,
    onSuccess: (cart) => client.setQueryData(key, cart),
    onError: () => client.invalidateQueries({ queryKey: key }),
  });
}

export const useAddToCart = () =>
  useCartMutation(async (input: { variant_id: number; quantity: number }) => (await api.post<Cart>("/cart/items", input)).data);

export const useUpdateCartItem = () =>
  useCartMutation(async ({ id, quantity }: { id: number; quantity: number }) =>
    (await api.patch<Cart>(`/cart/items/${id}`, { quantity })).data);

export const useRemoveCartItem = () =>
  useCartMutation(async (id: number) => (await api.delete<Cart>(`/cart/items/${id}`)).data);

export const useApplyCoupon = () =>
  useCartMutation(async (code: string) => (await api.post<Cart>("/cart/apply-coupon", { code })).data);

export const useRemoveCoupon = () =>
  useCartMutation(async (_: void) => (await api.delete<Cart>("/cart/remove-coupon")).data);
