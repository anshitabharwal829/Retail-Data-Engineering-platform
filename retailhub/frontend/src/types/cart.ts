export interface CartItem {
  id: number;
  variant_id: number;
  product_slug: string;
  product_name: string;
  variant_name: string;
  attributes: Record<string, string>;
  image_url: string | null;
  quantity: number;
  unit_price: string;
  price_when_added: string;
  line_total: string;
  stock_quantity: number;
  problem: string | null;
}

export interface Totals {
  subtotal: string;
  discount: string;
  tax: string;
  shipping: string;
  total: string;
  free_shipping_remaining: string;
}

export interface Cart {
  items: CartItem[];
  item_count: number;
  coupon_code: string | null;
  coupon_error: string | null;
  totals: Totals;
  can_checkout: boolean;
}
