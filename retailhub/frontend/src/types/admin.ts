/** Admin panel shapes (phase A6). Money is a string such as "1299.00"; times are UTC ISO strings. */

export interface AdminVariant {
  id: number;
  sku: string;
  name: string;
  attributes: Record<string, string>;
  price_override: string | null;
  price: string;
  stock: number;
  low_stock_threshold: number;
  is_active: boolean;
}

export interface AdminImage {
  id: number;
  url: string;
  alt_text: string | null;
  is_primary: boolean;
}

export interface ProductFields {
  name: string;
  category_id: number;
  brand: string | null;
  short_description: string | null;
  description: string | null;
  base_price: string;
  sale_price: string | null;
  sale_start: string | null;
  sale_end: string | null;
  weight_grams: number | null;
  tags: string[];
  is_featured: boolean;
  is_active: boolean;
}

export interface NewVariant {
  sku: string;
  name: string;
  attributes: Record<string, string>;
  price_override: string | null;
  low_stock_threshold: number;
  initial_stock: number;
}

export interface NewProduct extends ProductFields {
  sku: string;
  variants: NewVariant[];
}

export interface AdminProduct extends ProductFields {
  id: number;
  sku: string;
  slug: string;
  category_name: string;
  rating_average: string | null;
  rating_count: number;
  current_price: string;
  images: AdminImage[];
  variants: AdminVariant[];
  created_at: string;
  updated_at: string;
}

export interface AdminProductRow {
  id: number;
  sku: string;
  slug: string;
  name: string;
  brand: string | null;
  category_name: string;
  image_url: string | null;
  current_price: string;
  base_price: string;
  total_stock: number;
  variant_count: number;
  low_stock_variants: number;
  is_active: boolean;
  is_featured: boolean;
  updated_at: string;
}

export interface Paged<T> {
  items: T[];
  total: number;
}

export interface ImportReport {
  dry_run: boolean;
  products_created: number;
  products_updated: number;
  variants_created: number;
  variants_updated: number;
  errors: string[];
}

export interface InventoryLog {
  id: number;
  variant_sku: string;
  change_type: string;
  quantity_change: number;
  previous_quantity: number;
  new_quantity: number;
  reference_type: string;
  reference_id: string | null;
  notes: string | null;
  created_at: string;
}

export interface CustomerRow {
  id: number;
  email: string;
  first_name: string;
  last_name: string;
  phone: string | null;
  is_active: boolean;
  created_at: string;
  last_login_at: string | null;
  orders: number;
  total_spent: string;
  last_order_at: string | null;
}

export interface CustomerDetail extends CustomerRow {
  is_verified: boolean;
  wallet_balance: string;
  addresses: number;
  orders_list: { order_number: string; status: string; payment_method: string; total_amount: string; created_at: string }[];
  reviews: { id: number; product_name: string; product_slug: string; rating: number; title: string | null; body: string; is_visible: boolean; created_at: string }[];
  activity: { at: string; kind: "registered" | "login" | "order" | "status" | "review" | "wishlist"; text: string; link: string | null }[];
}

export type CouponStatus = "active" | "scheduled" | "expired" | "used_up" | "inactive";

export interface CouponFields {
  description: string | null;
  discount_type: "percentage" | "fixed";
  discount_value: string;
  min_order_amount: string | null;
  max_discount_amount: string | null;
  usage_limit: number | null;
  per_user_limit: number | null;
  valid_from: string | null;
  valid_until: string | null;
  is_active: boolean;
  applicable_categories: number[] | null;
  applicable_products: number[] | null;
}

export interface Coupon extends CouponFields {
  id: number;
  code: string;
  used_count: number;
  orders: number;
  discount_given: string;
  revenue: string;
  status: CouponStatus;
  created_at: string;
}

export interface DayTotals {
  orders: number;
  revenue: string;
  new_customers: number;
  carts_started: number;
  cart_conversion: number | null;
}

export interface DayRevenue {
  date: string; // YYYY-MM-DD, an IST day
  orders: number;
  revenue: string;
}

export interface TopProduct {
  product_id: number;
  name: string;
  slug: string;
  units: number;
  revenue: string;
}

export interface Dashboard {
  today: DayTotals;
  yesterday: DayTotals;
  date_from: string;
  date_to: string;
  revenue_by_day: DayRevenue[];
  top_products: TopProduct[];
  status_counts: { status: string; count: number }[];
  low_stock: { variant_id: number; sku: string; product_id: number; product_name: string; product_slug: string; variant_name: string; stock: number; threshold: number }[];
  recent_orders: { order_number: string; customer_name: string; status: string; payment_status: string; total_amount: string; created_at: string }[];
}

export interface TopQuery {
  query: string;
  searches: number;
  avg_results: number;
  clicks: number;
  click_through_rate: number | null;
}

export interface ZeroResultQuery {
  query: string;
  searches: number;
  last_searched: string;
}

export interface SearchAnalytics {
  searches: number;
  sessions: number;
  zero_results: number;
  zero_result_rate: number | null;
  click_through_rate: number | null;
  purchased: number;
  search_to_purchase_rate: number | null;
  top_queries: TopQuery[];
  zero_result_queries: ZeroResultQuery[];
}

export interface Analytics {
  date_from: string;
  date_to: string;
  totals: DayRevenue;
  sales_by_day: DayRevenue[];
  sales_by_category: { category: string; slug: string; units: number; revenue: string }[];
  sales_by_payment_method: { method: string; orders: number; revenue: string }[];
  top_products: TopProduct[];
  customer_cohorts: { month: string; customers: number; ordered: number; share_ordered: number }[];
  cart_outcomes: {
    active: number;
    converted: number;
    abandoned: number;
    merged: number;
    /** Abandoned, came back and then became an order (counted in converted too). */
    recovered: number;
    abandonment_rate: number | null;
  };
  coupons: { code: string; orders: number; discount_given: string; revenue: string }[];
  search: SearchAnalytics;
}

export interface ExportTable {
  name: string;
  columns: string[];
  date_fields: string[];
}
