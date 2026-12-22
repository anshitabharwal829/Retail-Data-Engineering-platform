// Money arrives as strings ("1299.00") so no precision is lost on the way

export interface CategoryRef {
  name: string;
  slug: string;
}

export interface CategoryNode extends CategoryRef {
  id: number;
  description: string | null;
  image_url: string | null;
  children: CategoryNode[];
}

export interface ProductSummary {
  id: number;
  slug: string;
  name: string;
  brand: string | null;
  category: CategoryRef;
  price: string;
  regular_price: string;
  discount_percent: number;
  image_url: string | null;
  in_stock: boolean;
  is_featured: boolean;
  /** Filled in once reviews exist (phase A5); the card shows stars only then. */
  rating_average?: string | null; // "4.33": decimals travel as strings
  rating_count?: number | null;
}

export interface FacetValue {
  value: string;
  count: number;
}

export interface ProductPage {
  items: ProductSummary[];
  next_cursor: string | null;
  brands: FacetValue[];
}

export type StockStatus = "in_stock" | "low_stock" | "out_of_stock";

export interface Variant {
  id: number;
  sku: string;
  name: string;
  attributes: Record<string, string>;
  price: string;
  regular_price: string;
  stock_status: StockStatus;
  stock_left: number | null;
}

export interface ProductDetail extends ProductSummary {
  sku: string;
  description: string | null;
  short_description: string | null;
  tags: string[];
  weight_grams: number | null;
  sale_ends_at: string | null;
  images: { url: string; alt_text: string | null }[];
  variants: Variant[];
  breadcrumbs: CategoryRef[];
}

export interface SearchResults {
  query: string;
  /** The logged search (first page only), for reporting which result was opened. */
  search_id: number | null;
  items: ProductSummary[];
  total: number;
  brands: FacetValue[];
  categories: FacetValue[];
}

export type Sort = "newest" | "price_asc" | "price_desc";
