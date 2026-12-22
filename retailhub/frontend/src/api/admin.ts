import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type {
  AdminProduct,
  AdminProductRow,
  Analytics,
  Coupon,
  CouponFields,
  CustomerDetail,
  CustomerRow,
  Dashboard,
  ExportTable,
  ImportReport,
  InventoryLog,
  NewProduct,
  NewVariant,
  Paged,
  ProductFields,
} from "@/types/admin";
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

// ---------- A6: dashboard, catalogue, customers, coupons, analytics, exports ----------

export function useDashboard() {
  return useQuery({
    queryKey: ["admin", "dashboard"],
    queryFn: async () => (await api.get<Dashboard>("/admin/dashboard/stats")).data,
    refetchInterval: 60_000,
  });
}

export function useAnalytics(dateFrom: string, dateTo: string) {
  return useQuery({
    queryKey: ["admin", "analytics", dateFrom, dateTo],
    queryFn: async () => (await api.get<Analytics>("/admin/analytics", { params: { date_from: dateFrom || undefined, date_to: dateTo || undefined } })).data,
    placeholderData: keepPreviousData,
  });
}

export function useAdminProducts(params: URLSearchParams) {
  return useQuery({
    queryKey: ["admin", "products", params.toString()],
    queryFn: async () => (await api.get<Paged<AdminProductRow>>("/admin/products", { params })).data,
    placeholderData: keepPreviousData,
  });
}

export function useAdminProduct(id: number | null) {
  return useQuery({
    queryKey: ["admin", "product", id],
    queryFn: async () => (await api.get<AdminProduct>(`/admin/products/${id}`)).data,
    enabled: id !== null,
  });
}

export function useInventoryLogs(id: number | null) {
  return useQuery({
    queryKey: ["admin", "product", id, "logs"],
    queryFn: async () => (await api.get<InventoryLog[]>(`/admin/products/${id}/inventory-logs`)).data,
    enabled: id !== null,
  });
}

/** Every product change returns the whole product: cache it and refresh the lists. */
function useProductMutation<T>(fn: (input: T) => Promise<AdminProduct>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (product) => {
      client.setQueryData(["admin", "product", product.id], product);
      void client.invalidateQueries({ queryKey: ["admin", "products"] });
      void client.invalidateQueries({ queryKey: ["admin", "product", product.id, "logs"] });
      void client.invalidateQueries({ queryKey: ["admin", "dashboard"] });
    },
  });
}

export const useCreateProduct = () =>
  useProductMutation(async (body: NewProduct) => (await api.post<AdminProduct>("/admin/products", body)).data);

export const useUpdateProduct = (id: number) =>
  useProductMutation(async (body: ProductFields) => (await api.put<AdminProduct>(`/admin/products/${id}`, body)).data);

export const useAddVariant = (id: number) =>
  useProductMutation(async (body: NewVariant) => (await api.post<AdminProduct>(`/admin/products/${id}/variants`, body)).data);

export const useUpdateVariant = () =>
  useProductMutation(async ({ id, ...body }: { id: number; name?: string; price_override?: string | null; clear_price_override?: boolean; low_stock_threshold?: number; is_active?: boolean }) =>
    (await api.patch<AdminProduct>(`/admin/variants/${id}`, body)).data);

export const useChangeStock = () =>
  useProductMutation(async ({ id, ...body }: { id: number; change: number; change_type: "restock" | "adjustment"; notes: string | null }) =>
    (await api.post<AdminProduct>(`/admin/variants/${id}/stock`, body)).data);

export const useAddImage = (id: number) =>
  useProductMutation(async (body: { url: string; alt_text: string | null }) => (await api.post<AdminProduct>(`/admin/products/${id}/images`, body)).data);

export const usePrimaryImage = (id: number) =>
  useProductMutation(async (imageId: number) => (await api.post<AdminProduct>(`/admin/products/${id}/images/${imageId}/primary`)).data);

export function useImportProducts() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ csv, dryRun }: { csv: string; dryRun: boolean }) =>
      (await api.post<ImportReport>("/admin/import/products", csv, { params: { dry_run: dryRun }, headers: { "Content-Type": "text/csv" } })).data,
    onSuccess: (report) => {
      if (!report.dry_run && report.errors.length === 0) void client.invalidateQueries({ queryKey: ["admin"] });
    },
  });
}

export function useCustomers(params: URLSearchParams) {
  return useQuery({
    queryKey: ["admin", "customers", params.toString()],
    queryFn: async () => (await api.get<Paged<CustomerRow>>("/admin/customers", { params })).data,
    placeholderData: keepPreviousData,
  });
}

export function useCustomer(id: number) {
  return useQuery({
    queryKey: ["admin", "customer", id],
    queryFn: async () => (await api.get<CustomerDetail>(`/admin/customers/${id}`)).data,
  });
}

export function useSetCustomerActive(id: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (isActive: boolean) => (await api.patch<CustomerDetail>(`/admin/customers/${id}`, { is_active: isActive })).data,
    onSuccess: (customer) => {
      client.setQueryData(["admin", "customer", id], customer);
      void client.invalidateQueries({ queryKey: ["admin", "customers"] });
    },
  });
}

export function useCoupons() {
  return useQuery({
    queryKey: ["admin", "coupons"],
    queryFn: async () => (await api.get<Coupon[]>("/admin/coupons")).data,
  });
}

export function useSaveCoupon() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, code, fields }: { id: number | null; code: string; fields: CouponFields }) =>
      id === null
        ? (await api.post<Coupon>("/admin/coupons", { code, ...fields })).data
        : (await api.put<Coupon>(`/admin/coupons/${id}`, fields)).data,
    onSuccess: () => client.invalidateQueries({ queryKey: ["admin", "coupons"] }),
  });
}

export function useExportTables() {
  return useQuery({
    queryKey: ["admin", "export-tables"],
    queryFn: async () => (await api.get<ExportTable[]>("/admin/export")).data,
    staleTime: Infinity,
  });
}

/**
 * Downloads go through axios, not a plain link: the API wants the access token
 * in a header, which a link cannot send. The file name comes from the server.
 */
export async function downloadCsv(path: string, params: Record<string, string | undefined> = {}) {
  let response;
  try {
    response = await api.get<Blob>(path, { params, responseType: "blob" });
  } catch (error) {
    // Error bodies arrive as a Blob too: turn them back into JSON so errorMessage can read them
    const data = (error as { response?: { data?: unknown } }).response?.data;
    if (data instanceof Blob) {
      try {
        (error as { response: { data: unknown } }).response.data = JSON.parse(await data.text());
      } catch {
        /* not JSON: keep the generic message */
      }
    }
    throw error;
  }
  const disposition = String(response.headers["content-disposition"] ?? "");
  const name = /filename="([^"]+)"/.exec(disposition)?.[1] ?? "export.csv";
  const url = URL.createObjectURL(response.data);
  const link = Object.assign(document.createElement("a"), { href: url, download: name });
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  return name;
}
