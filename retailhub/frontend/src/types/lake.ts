/** The data platform's Gold layer, as /analytics/* serves it (phase B12). Amounts are ₹ numbers with paise. */

export interface LakeDay {
  date: string; // an IST day, YYYY-MM-DD
  revenue: number;
  orders: number;
  items: number;
  avg_order_value: number;
}

export interface LakeMonth {
  year: number;
  month: number;
  revenue: number;
  orders: number;
  items: number;
  avg_order_value: number;
  growth_pct: number | null;
}

export interface LakeProduct {
  product_id: number;
  product_name: string;
  category: string;
  revenue: number;
  quantity: number;
  order_count: number;
}

export interface LakeCustomer {
  customer_id: number;
  customer_name: string;
  city: string | null;
  total_spend: number;
  order_count: number;
  avg_order_value: number;
  last_order_date: string | null;
}

export interface LakePaymentMethod {
  method: string;
  total: number;
  successful: number;
  failed: number;
  success_rate: number | null; // a fraction: 0.92 = 92 %
  failure_rate: number | null;
  amount: number;
}

export interface LakePayments {
  total: number;
  successful: number;
  failed: number;
  success_rate: number | null;
  failure_rate: number | null;
  by_method: LakePaymentMethod[];
}

export interface LakeAlert {
  product_id: number;
  variant_id: number;
  sku: string;
  product_name: string;
  category: string;
  warehouse_id: string;
  stock_quantity: number;
  alert_level: "OUT_OF_STOCK" | "LOW" | string;
}

export interface PipelineRun {
  run_id: string;
  status: "SUCCESS" | "FAILED" | string;
  mode: string;
  from_stage: string | null;
  started_at: string;
  finished_at: string;
  duration: number;
  revenue: number | null;
  records_processed: number;
  rejected: number;
  duplicates: number;
  checks_passed: number;
  checks_total: number;
  warnings: string[];
  error: string | null;
}

export type PipelineStatus = ({ available: true } & PipelineRun) | { available: false; message: string };

export interface PipelineStage {
  stage: string;
  status: string;
  duration: number | null;
  datasets: Record<string, Record<string, number | string>>;
  checks_passed: number;
  checks_total: number;
}

export interface PipelineRunDetail extends PipelineRun {
  stages: PipelineStage[];
}

export interface DatasetRejections {
  dataset: string;
  input: number;
  valid: number;
  rejected: number;
  duplicates: number;
  by_rule: Record<string, number>;
}
