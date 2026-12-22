export type PaymentMethod = "cod" | "upi" | "card_mock" | "wallet_mock";
export type PaymentStatus = "pending" | "paid" | "failed" | "refunded";
export type OrderStatus =
  | "pending" | "confirmed" | "processing" | "shipped" | "delivered"
  | "cancelled" | "returned" | "refund_requested" | "refunded";

export interface Address {
  id: number;
  label: "home" | "work" | "other";
  full_name: string;
  phone: string;
  address_line_1: string;
  address_line_2: string | null;
  city: string;
  state: string;
  pincode: string;
  country: string;
  is_default: boolean;
}

export type AddressInput = Omit<Address, "id" | "country">;

export interface OrderItem {
  variant_id: number;
  product_slug: string | null;
  image_url: string | null;
  product_name: string;
  variant_name: string;
  quantity: number;
  unit_price: string;
  discount_per_unit: string;
  tax_per_unit: string;
  line_total: string;
}

export interface StatusChange {
  from_status: OrderStatus | null;
  to_status: OrderStatus;
  notes: string | null;
  created_at: string;
}

export interface Order {
  order_number: string;
  status: OrderStatus;
  payment_method: PaymentMethod;
  payment_status: PaymentStatus;
  subtotal: string;
  discount_amount: string;
  tax_amount: string;
  shipping_amount: string;
  total_amount: string;
  currency: string;
  coupon_code: string | null;
  cancel_reason: string | null;
  notes: string | null;
  created_at: string;
  items: OrderItem[];
  history: StatusChange[];
  shipping_address: Address;
  billing_address: Address;
  can_cancel: boolean;
  can_return: boolean;
}

export interface AdminOrder extends Order {
  customer: { id: number; email: string; name: string };
  allowed_next: OrderStatus[];
}

export interface AdminOrderRow {
  order_number: string;
  customer_email: string;
  customer_name: string;
  status: OrderStatus;
  payment_method: PaymentMethod;
  payment_status: PaymentStatus;
  total_amount: string;
  item_count: number;
  created_at: string;
}

export interface AdminOrderList {
  items: AdminOrderRow[];
  total: number;
  status_counts: Partial<Record<OrderStatus, number>>;
}

export interface OrderSummary {
  order_number: string;
  status: OrderStatus;
  payment_status: PaymentStatus;
  total_amount: string;
  item_count: number;
  first_item: string;
  created_at: string;
}

export interface PlaceOrderInput {
  shipping_address_id: number;
  payment_method: PaymentMethod;
  card_number?: string;
  notes?: string;
  expected_total: string;
}
