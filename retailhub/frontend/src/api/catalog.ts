import { isAxiosError } from "axios";
import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";

import type {
  CategoryNode,
  ProductDetail,
  ProductPage,
  ProductSummary,
  SearchResults,
} from "@/types/catalog";

import { useAuth } from "@/stores/auth";

import { api } from "./client";

export interface ProductFilters {
  category?: string;
  brand?: string[];
  min_price?: string;
  max_price?: string;
  in_stock?: boolean;
  featured?: boolean;
  on_sale?: boolean;
  min_rating?: string;
  sort?: string;
  limit?: number;
}

/** Turns filters into query params, dropping empty values. */
function toParams(filters: Record<string, unknown>): URLSearchParams {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (Array.isArray(value)) value.forEach((v) => params.append(key, String(v)));
    else if (value !== undefined && value !== "" && value !== false) params.set(key, String(value));
  }
  return params;
}

export function useCategories() {
  return useQuery({
    queryKey: ["categories"],
    queryFn: async () => (await api.get<CategoryNode[]>("/categories")).data,
    staleTime: 10 * 60 * 1000,
  });
}

export function useProducts(filters: ProductFilters) {
  return useInfiniteQuery({
    queryKey: ["products", filters],
    queryFn: async ({ pageParam }) => {
      const params = toParams({ ...filters, cursor: pageParam });
      return (await api.get<ProductPage>("/products", { params })).data;
    },
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    placeholderData: keepPreviousData,
  });
}

export function useProduct(slug: string) {
  return useQuery({
    queryKey: ["product", slug],
    queryFn: async () => (await api.get<ProductDetail>(`/products/${encodeURIComponent(slug)}`)).data,
    retry: (count, error) => !(isAxiosError(error) && error.response?.status === 404) && count < 1,
  });
}

export function useRelated(slug: string) {
  return useQuery({
    queryKey: ["related", slug],
    queryFn: async () =>
      (await api.get<ProductSummary[]>(`/products/${encodeURIComponent(slug)}/related`)).data,
  });
}

export interface SearchFilters extends Omit<ProductFilters, "featured" | "on_sale"> {
  q: string;
  offset?: number;
  /** Type-ahead suggestions are not logged as searches. */
  suggest?: boolean;
}

export function useSearch(filters: SearchFilters, enabled = true) {
  return useQuery({
    queryKey: ["search", filters],
    queryFn: async () =>
      (await api.get<SearchResults>("/search", { params: toParams({ ...filters }) })).data,
    enabled,
    placeholderData: keepPreviousData,
  });
}

/** Products this shopper (signed in, or this browser's session) viewed last, newest first. */
export function useRecentlyViewed(limit = 8) {
  const userId = useAuth((s) => s.user?.id);
  return useQuery({
    queryKey: ["recently-viewed", userId ?? null, limit],
    queryFn: async () => (await api.get<ProductSummary[]>("/recently-viewed", { params: { limit } })).data,
  });
}
