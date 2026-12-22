import type { StockStatus } from "./catalog";

export interface Review {
  id: number;
  rating: number;
  title: string | null;
  body: string;
  author: string;
  is_verified_purchase: boolean;
  helpful_count: number;
  voted_helpful: boolean;
  is_mine: boolean;
  created_at: string;
  updated_at: string;
}

export interface RatingSummary {
  average: string | null;
  count: number;
  distribution: Record<string, number>; // "5" -> count
}

export interface ReviewPage {
  summary: RatingSummary;
  items: Review[];
  total: number;
  viewer: { can_review: boolean; reason: string | null; my_review: Review | null } | null;
}

export interface MyReview extends Review {
  product_slug: string;
  product_name: string;
  image_url: string | null;
}

export type ReviewSort = "recent" | "helpful" | "highest" | "lowest";

export interface ReviewInput {
  rating: number;
  title: string | null;
  body: string;
}

export interface WishlistItem {
  id: number;
  variant_id: number;
  product_slug: string;
  product_name: string;
  brand: string | null;
  variant_name: string;
  image_url: string | null;
  price: string;
  regular_price: string;
  discount_percent: number;
  stock_status: StockStatus;
  added_at: string;
}

export type NotificationType = "order_update" | "promotion" | "price_drop" | "back_in_stock" | "system";

export interface Notification {
  id: number;
  type: NotificationType;
  title: string;
  message: string;
  is_read: boolean;
  link: string | null;
  created_at: string;
}

export interface NotificationPage {
  items: Notification[];
  unread_count: number;
  next_cursor: number | null;
}
