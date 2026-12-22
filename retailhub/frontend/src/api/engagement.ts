import { keepPreviousData, useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useAuth } from "@/stores/auth";
import type { Cart } from "@/types/cart";
import type {
  MyReview,
  NotificationPage,
  Review,
  ReviewInput,
  ReviewPage,
  ReviewSort,
  WishlistItem,
} from "@/types/engagement";

import { useCartKey } from "./cart";
import { api } from "./client";

// ---------- reviews ----------

export function useReviews(slug: string, opts: { sort: ReviewSort; rating: number | null; limit: number }) {
  const userId = useAuth((s) => s.user?.id);
  return useQuery({
    // The viewer block differs per person, so the user is part of the key
    queryKey: ["reviews", slug, userId ?? "guest", opts],
    queryFn: async () =>
      (
        await api.get<ReviewPage>(`/products/${encodeURIComponent(slug)}/reviews`, {
          params: { sort: opts.sort, limit: opts.limit, ...(opts.rating ? { rating: opts.rating } : {}) },
        })
      ).data,
    placeholderData: keepPreviousData,
  });
}

function useRefreshReviews(slug: string) {
  const client = useQueryClient();
  return () => {
    void client.invalidateQueries({ queryKey: ["reviews", slug] });
    void client.invalidateQueries({ queryKey: ["product", slug] });
    void client.invalidateQueries({ queryKey: ["products"] });
    void client.invalidateQueries({ queryKey: ["my-reviews"] });
  };
}

export function useWriteReview(slug: string) {
  const refresh = useRefreshReviews(slug);
  return useMutation({
    mutationFn: async (input: ReviewInput) =>
      (await api.post<Review>("/me/reviews", { ...input, product_slug: slug })).data,
    onSuccess: refresh,
  });
}

export function useEditReview(slug: string) {
  const refresh = useRefreshReviews(slug);
  return useMutation({
    mutationFn: async ({ id, input }: { id: number; input: ReviewInput }) =>
      (await api.patch<Review>(`/me/reviews/${id}`, input)).data,
    onSuccess: refresh,
  });
}

export function useHelpfulVote(slug: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => (await api.post<Review>(`/reviews/${id}/helpful`)).data,
    onSuccess: () => client.invalidateQueries({ queryKey: ["reviews", slug] }),
  });
}

export function useMyReviews() {
  return useQuery({
    queryKey: ["my-reviews"],
    queryFn: async () => (await api.get<MyReview[]>("/me/reviews")).data,
  });
}

// ---------- wishlist ----------

export function useWishlist() {
  const user = useAuth((s) => s.user);
  return useQuery({
    queryKey: ["wishlist", user?.id],
    queryFn: async () => (await api.get<WishlistItem[]>("/me/wishlist")).data,
    enabled: user !== null,
  });
}

function useWishlistMutation<T>(fn: (arg: T) => Promise<WishlistItem[]>) {
  const client = useQueryClient();
  const userId = useAuth((s) => s.user?.id);
  return useMutation({
    mutationFn: fn,
    onSuccess: (items) => client.setQueryData(["wishlist", userId], items),
  });
}

export const useAddToWishlist = () =>
  useWishlistMutation(async (variantId: number) => (await api.post<WishlistItem[]>("/me/wishlist", { variant_id: variantId })).data);

export const useRemoveFromWishlist = () =>
  useWishlistMutation(async (id: number) => (await api.delete<WishlistItem[]>(`/me/wishlist/${id}`)).data);

export function useMoveToCart() {
  const client = useQueryClient();
  const cartKey = useCartKey();
  return useMutation({
    mutationFn: async (id: number) => (await api.post<Cart>(`/me/wishlist/${id}/move-to-cart`)).data,
    onSuccess: (cart) => {
      client.setQueryData(cartKey, cart);
      void client.invalidateQueries({ queryKey: ["wishlist"] });
    },
  });
}

export function useSaveForLater() {
  const client = useQueryClient();
  const cartKey = useCartKey();
  return useMutation({
    mutationFn: async (cartItemId: number) => (await api.post<Cart>(`/cart/items/${cartItemId}/save-for-later`)).data,
    onSuccess: (cart) => {
      client.setQueryData(cartKey, cart);
      void client.invalidateQueries({ queryKey: ["wishlist"] });
    },
  });
}

// ---------- notifications ----------

const POLL_MS = 30_000;

export function useUnreadCount() {
  const user = useAuth((s) => s.user);
  return useQuery({
    queryKey: ["notifications", "unread", user?.id],
    queryFn: async () => (await api.get<{ unread_count: number }>("/me/notifications/unread-count")).data.unread_count,
    enabled: user !== null,
    refetchInterval: POLL_MS, // new order updates show up without a reload
    refetchIntervalInBackground: false,
  });
}

export function useNotifications(limit: number, enabled = true) {
  const user = useAuth((s) => s.user);
  return useInfiniteQuery({
    queryKey: ["notifications", "list", user?.id, limit],
    queryFn: async ({ pageParam }) =>
      (await api.get<NotificationPage>("/me/notifications", { params: { limit, ...(pageParam ? { before: pageParam } : {}) } })).data,
    initialPageParam: undefined as number | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    enabled: enabled && user !== null,
  });
}

export function useMarkRead() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => (await api.post(`/me/notifications/${id}/read`)).data,
    onSuccess: () => client.invalidateQueries({ queryKey: ["notifications"] }),
  });
}

export function useMarkAllRead() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async () => (await api.post("/me/notifications/read-all")).data,
    onSuccess: () => client.invalidateQueries({ queryKey: ["notifications"] }),
  });
}
