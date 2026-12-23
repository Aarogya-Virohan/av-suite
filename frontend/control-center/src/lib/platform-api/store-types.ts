/*
 * Types for /platform/store (docs/marketplace/API_CONTRACT.md,
 * backend/app/schemas/platform_store.py). Names are the column names.
 * Writes send image paths; answers carry the path and the url.
 */

export const TOOL_GROUPS = ['clinical', 'management'] as const;
export type ToolGroup = (typeof TOOL_GROUPS)[number];

export const TOOL_STATES = ['live', 'coming_soon', 'hidden'] as const;
export type ToolState = (typeof TOOL_STATES)[number];

export const STOCK_STATES = ['in_stock', 'made_to_order', 'out_of_stock'] as const;
export type StockState = (typeof STOCK_STATES)[number];

export const POST_KINDS = ['article', 'newsletter'] as const;
export type PostKind = (typeof POST_KINDS)[number];

/** Wire values. The screen always says "Published" / "Not published". */
export const POST_STATUS = { published: 'published', notPublished: 'draft' } as const;
export type PostStatus = (typeof POST_STATUS)[keyof typeof POST_STATUS];

export const SITE_ITEM_KINDS = ['website', 'banner'] as const;
export type SiteItemKind = (typeof SITE_ITEM_KINDS)[number];

/** Limits of the backend schemas. */
export const STORE_LIMITS = { text: 5000, list: 50, blocks: 100, name: 255, name120: 120, url: 2000, paise: 10 ** 12, order: 2 ** 31 - 1 } as const;
export const STORE_SLUG = /^[a-z0-9]+(-[a-z0-9]+)*$/;
export const IMAGE_MAX_BYTES = 10 * 1024 * 1024;
export const IMAGE_TYPES = ['image/jpeg', 'image/png', 'image/webp'] as const;

export interface Outcome {
  title: string;
  text: string;
}
export interface Spec {
  label: string;
  value: string;
}
export interface Question {
  question: string;
  answer: string;
}
export interface ImageIn {
  path: string;
  alt: string;
}
export interface PlatformImage extends ImageIn {
  url: string;
}

interface Row {
  id: string;
  created_at: string;
  updated_at: string;
}

/* Tools (no create, no delete) */
export interface StoreToolFields {
  slug: string;
  product_key: string | null;
  name: string;
  tool_group: ToolGroup;
  verb: string | null;
  summary: string;
  outcomes: Outcome[];
  image_path: string | null;
  is_dark: boolean;
  state: ToolState;
  sort_order: number;
  seo_title: string | null;
  seo_description: string | null;
}
export type StoreToolUpdate = Partial<StoreToolFields>;
export interface StoreTool extends Row, StoreToolFields {
  image_url: string | null;
}

/* Categories and brands */
export interface StoreCategoryFields {
  name: string;
  slug: string;
  sort_order: number;
  is_active: boolean;
}
export type StoreCategory = Row & StoreCategoryFields;
export interface StoreBrandFields extends StoreCategoryFields {
  country_code: string | null;
}
export type StoreBrand = Row & StoreBrandFields;

/* Equipment */
export interface StoreProductFields {
  slug: string;
  name: string;
  category_id: string;
  brand_id: string | null;
  summary: string | null;
  description: string | null;
  /** Before GST. The three price values are sent together: all set or all null. */
  price_paise: number | null;
  gst_rate: number | null;
  total_paise: number | null;
  hsn_code: string | null;
  images: ImageIn[];
  specs: Spec[];
  stock_state: StockState;
  is_published: boolean;
  sort_order: number;
  seo_title: string | null;
  seo_description: string | null;
}
export type StoreProductUpdate = Partial<StoreProductFields>;
export interface StoreProduct extends Row, Omit<StoreProductFields, 'images'> {
  currency: string;
  images: PlatformImage[];
}

/* Articles and newsletter issues */
export type PlainBlock =
  | { type: 'heading'; text: string }
  | { type: 'text'; text: string }
  | { type: 'list'; items: string[] }
  | { type: 'note'; title: string; text: string }
  | { type: 'link'; text: string; url: string };
export type BlockIn = PlainBlock | ({ type: 'image' } & ImageIn);
export type BlockOut = PlainBlock | ({ type: 'image' } & PlatformImage);

/** read_minutes and published_at belong to the server, so they are not here. */
export interface ContentPostFields {
  kind: PostKind;
  slug: string;
  title: string;
  summary: string;
  topic: string;
  reader: string | null;
  author_name: string | null;
  cover_image_path: string | null;
  cover_alt: string | null;
  blocks: BlockIn[];
  questions: Question[];
  seo_title: string | null;
  seo_description: string | null;
  status: PostStatus;
}
export type ContentPostUpdate = Partial<ContentPostFields>;
export interface ContentPost extends Row, Omit<ContentPostFields, 'blocks'> {
  blocks: BlockOut[];
  cover_image_url: string | null;
  read_minutes: number;
  published_at: string | null;
  created_by_operator_id: string | null;
}

/* Website links and banners */
export interface StoreSiteItemFields {
  kind: SiteItemKind;
  title: string;
  text: string | null;
  url: string | null;
  button_label: string | null;
  starts_at: string | null;
  ends_at: string | null;
  is_active: boolean;
  sort_order: number;
}
export type StoreSiteItemUpdate = Partial<StoreSiteItemFields>;
export type StoreSiteItem = Row & StoreSiteItemFields;

export interface ImageUpload {
  path: string;
  url: string;
}
export interface NewsletterCount {
  total: number;
  active: number;
}
