// The shapes the marketplace pages use. lib/store-map.ts builds them from the API.

export interface StoreImage { url: string; alt: string }

export interface ToolPrice {
  /** For example "Monthly plan". */
  plan: string;
  /** For example "₹1,180 incl. GST". */
  text: string;
}

export interface StoreTool {
  slug: string;
  productKey: string | null;
  name: string;
  verb: string;
  summary: string;
  group: 'clinical' | 'management';
  image: StoreImage | null;
  dark: boolean;
  comingSoon: boolean;
  outcomes: { title: string; text: string }[];
  seoTitle: string | null;
  seoDescription: string | null;
  /** null = "Price at launch". */
  price: ToolPrice | null;
}

export interface StoreProduct {
  slug: string;
  name: string;
  category: string;
  /** null = shown only under "All brands". */
  brand: 'Indian brands' | 'International brands' | null;
  image: StoreImage | null;
}

export type PostBlock =
  | { type: 'heading'; text: string }
  | { type: 'text'; text: string }
  | { type: 'list'; items: string[] }
  | { type: 'note'; title: string; text: string }
  | { type: 'image'; image: StoreImage }
  | { type: 'link'; text: string; url: string };

export interface StorePost {
  slug: string;
  title: string;
  summary: string;
  topic: string;
  reader: string | null;
  author: string | null;
  minutes: number;
  image: StoreImage | null;
  publishedAt: string;
}

export interface StorePostDetail extends StorePost {
  blocks: PostBlock[];
  questions: { question: string; answer: string }[];
  seoTitle: string | null;
  seoDescription: string | null;
}

export interface SiteItem {
  title: string;
  text: string | null;
  url: string | null;
  buttonLabel: string | null;
}

export interface SiteItems { websites: SiteItem[]; banners: SiteItem[] }

/** A picture that belongs to the page design (public/store). */
export const picture = (name: string) => `/store/${name}.webp`;
