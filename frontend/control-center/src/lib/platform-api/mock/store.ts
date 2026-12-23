/*
 * In-memory /platform/store, after docs/marketplace/API_CONTRACT.md and
 * backend/app/schemas/platform_store.py: same limits, partial updates that
 * refuse unknown fields, price values together, 403 for Support.
 */
import type { StoreApi } from '../api';
import { PlatformApiError } from '../errors';
import type { PlatformPermission } from '../../platform-rbac';
import {
  IMAGE_MAX_BYTES,
  IMAGE_TYPES,
  POST_KINDS,
  POST_STATUS,
  SITE_ITEM_KINDS,
  STOCK_STATES,
  STORE_LIMITS,
  STORE_SLUG,
  TOOL_GROUPS,
  TOOL_STATES,
  type BlockIn,
  type BlockOut,
  type ContentPost,
  type ItemResponse,
  type PageResponse,
  type PaginationParams,
} from '../types';
import { buildStoreSeed, type MockStoreState } from './store-seed';

type Check = (value: unknown, path: (string | number)[]) => unknown;
type Schema = Record<string, Check>;
type Values = Record<string, unknown>;

function refuse(path: (string | number)[], why = 'is not valid'): never {
  const names = path.filter((p): p is string => typeof p === 'string');
  const field = names[names.length - 1] ?? null;
  throw new PlatformApiError(422, { code: 'VALIDATION_ERROR', message: `${field ?? 'Value'} ${why}.`, field }, path);
}

/* Field rules, one per backend type */
const text = (max: number, required = false, trim = required): Check => (value, path) => {
  if (typeof value !== 'string') return refuse(path);
  const out = trim ? value.trim() : value;
  if (required && !out) refuse(path, 'is required');
  if (out.length > max) refuse(path, 'is too long');
  return out;
};
const orNull = (check: Check): Check => (value, path) => (value === null ? null : check(value, path));
const oneOf = (allowed: readonly string[]): Check => (value, path) => (allowed.includes(value as string) ? value : refuse(path, 'is not an allowed value'));
const bool: Check = (value, path) => (typeof value === 'boolean' ? value : refuse(path));
const int = (min: number, max: number): Check => (value, path) => (Number.isInteger(value) && (value as number) >= min && (value as number) <= max ? value : refuse(path, 'is out of range'));
const pattern = (regex: RegExp, max: number): Check => (value, path) => (typeof value === 'string' && value.length <= max && regex.test(value) ? value : refuse(path));
const list = (check: Check, max: number, min = 0): Check => (value, path) => {
  if (!Array.isArray(value) || value.length > max || value.length < min) return refuse(path);
  return value.map((entry, i) => check(entry, [...path, i]));
};
const object = (schema: Schema): Check => (value, path) => {
  if (!value || typeof value !== 'object') return refuse(path);
  return Object.fromEntries(Object.entries(schema).map(([key, check]) => [key, check((value as Values)[key], [...path, key])]));
};
const webUrl: Check = (value, path) =>
  typeof value === 'string' && value.length <= STORE_LIMITS.url && /^https?:\/\/[^\s\\/]+[^\s\\]*$/i.test(value) ? value : refuse(path);
const imagePath: Check = (value, path) => {
  if (typeof value !== 'string' || !value || value.length > 500 || /\.\.|[\\:%?#]/.test(value)) return refuse(path);
  const bundled = value.startsWith('/store/');
  const parts = (bundled ? value.slice(7) : value).split('/');
  return parts.some((p) => p === '' || p === '.') || (bundled && parts.length > 1) ? refuse(path) : value;
};
const when: Check = (value, path) => (typeof value === 'string' && /(Z|[+-]\d{2}:\d{2})$/.test(value) && !Number.isNaN(Date.parse(value)) ? value : refuse(path, 'is not a valid date'));
const gst: Check = (value, path) =>
  typeof value === 'number' && value >= 0 && value <= 100 && Math.abs(value * 100 - Math.round(value * 100)) < 1e-6 ? value : refuse(path, 'is out of range');

const L = STORE_LIMITS;
const name120 = text(L.name120, true);
const name255 = text(L.name, true);
const need = text(L.text, true);
const long = text(L.text);
const short = text(255);
const order = int(-L.order - 1, L.order);
const slug = (max: number) => pattern(STORE_SLUG, max);
const image = object({ path: imagePath, alt: short });

const BLOCKS: Record<string, Schema> = {
  heading: { text: need },
  text: { text: need },
  list: { items: list(need, L.list, 1) },
  note: { title: name255, text: need },
  image: { path: imagePath, alt: short },
  link: { text: need, url: webUrl },
};
const block: Check = (value, path) => {
  const type = (value as { type?: string } | null)?.type ?? '';
  if (!Object.hasOwn(BLOCKS, type)) return refuse([...path, 'type'], 'is not an allowed value');
  return { type, ...(object(BLOCKS[type])(value, [...path, type]) as Values) };
};

const seo: Schema = { seo_title: orNull(short), seo_description: orNull(long) };
const TOOL: Schema = {
  slug: slug(120), product_key: orNull(text(80, true)), name: name255, tool_group: oneOf(TOOL_GROUPS), verb: orNull(text(60)), summary: long,
  outcomes: list(object({ title: name255, text: need }), L.list), image_path: orNull(imagePath), is_dark: bool, state: oneOf(TOOL_STATES), sort_order: order, ...seo,
};
const CATEGORY: Schema = { name: name120, slug: slug(120), sort_order: order, is_active: bool };
const BRAND: Schema = { ...CATEGORY, country_code: orNull(pattern(/^[A-Z]{2}$/, 2)) };
const PRODUCT: Schema = {
  slug: slug(160), name: name255, category_id: text(36, true), brand_id: orNull(text(36, true)), summary: orNull(long), description: orNull(long),
  price_paise: orNull(int(1, L.paise)), gst_rate: orNull(gst), total_paise: orNull(int(1, L.paise)), hsn_code: orNull(text(8)),
  images: list(image, L.list), specs: list(object({ label: name120, value: need }), L.list), stock_state: oneOf(STOCK_STATES), is_published: bool, sort_order: order, ...seo,
};
const POST: Schema = {
  kind: oneOf(POST_KINDS), slug: slug(160), title: name255, summary: need, topic: text(80, true), reader: orNull(text(120)), author_name: orNull(text(120)),
  cover_image_path: orNull(imagePath), cover_alt: orNull(short), blocks: list(block, L.blocks), questions: list(object({ question: need, answer: need }), L.list),
  status: oneOf(Object.values(POST_STATUS)), ...seo,
};
const SITE_ITEM: Schema = {
  kind: oneOf(SITE_ITEM_KINDS), title: name255, text: orNull(long), url: orNull(webUrl), button_label: orNull(text(60)),
  starts_at: orNull(when), ends_at: orNull(when), is_active: bool, sort_order: order,
};

/** Checks what was sent. Unknown fields are refused; `required` is for creates. */
function check(schema: Schema, body: object, required: readonly string[] = []): Values {
  const sent = body as Values;
  for (const key of Object.keys(sent)) if (!Object.hasOwn(schema, key)) refuse([key], 'is not an allowed field');
  for (const key of required) if (sent[key] === undefined) refuse([key], 'is required');
  return Object.fromEntries(Object.entries(sent).filter(([, v]) => v !== undefined).map(([key, value]) => [key, schema[key](value, [key])]));
}

const PRICE = ['price_paise', 'gst_rate', 'total_paise'] as const;
function checkPrice(values: Values) {
  const sent = PRICE.filter((key) => key in values);
  if (sent.length === 0) return;
  const empty = PRICE.filter((key) => values[key] === null).length;
  if (sent.length < 3 || (empty !== 0 && empty !== 3)) refuse(['price_paise']);
  if (empty === 0 && (values.total_paise as number) < (values.price_paise as number)) refuse(['total_paise']);
}

const item = <T>(data: unknown) => ({ data, meta: null }) as ItemResponse<T>;
/** A bundled picture keeps its path; an uploaded one lives for this page only. */
const uploads = new Map<string, string>();
const urlOf = (path: string) => (path.startsWith('/store/') ? path : (uploads.get(path) ?? `https://bucket.invalid/${path}`));
const withUrl = (blocks: BlockIn[]): BlockOut[] => blocks.map((b) => (b.type === 'image' ? { ...b, url: urlOf(b.path) } : b));
/** The server counts the words: 200 a minute, at least 1. */
const minutes = (blocks: BlockOut[]) => Math.max(1, Math.ceil(JSON.stringify(blocks).split(/\s+/).length / 200));

interface Tools {
  auth: (permission: PlatformPermission) => { id: string };
  now: () => Date;
  newId: (kind: string) => string;
  page: <T>(rows: T[], params: PaginationParams) => PageResponse<T>;
  productKeys: () => string[];
}

export class MockStore {
  readonly state: MockStoreState;

  constructor(now: Date, state?: MockStoreState | null) {
    this.state = state ?? buildStoreSeed(now);
  }

  api({ auth, now, newId, page, productKeys }: Tools): StoreApi {
    const s = this.state;
    const read = () => auth('platform.store.read');
    const manage = () => auth('platform.store.manage');
    const find = <T extends { id: string }>(rows: T[], id: string): T => {
      const row = rows.find((r) => r.id === id);
      if (!row) throw new PlatformApiError(404, { code: 'NOT_FOUND', message: 'Not found.' });
      return row;
    };
    const freeSlug = (rows: { id: string; slug: string }[], values: Values, id?: string) => {
      if (rows.some((r) => r.slug === values.slug && r.id !== id)) {
        throw new PlatformApiError(409, { code: 'CONFLICT', message: 'This slug is already used.', field: 'slug' });
      }
    };
    const insert = <T extends { id: string }>(rows: T[], kind: string, values: Values): T => {
      const ts = now().toISOString();
      const row = { id: newId(kind), created_at: ts, updated_at: ts, ...values } as unknown as T;
      rows.push(row);
      return row;
    };
    const change = <T extends object>(row: T, values: Values): T => Object.assign(row, values, { updated_at: now().toISOString() });
    const byOrder = <T extends { sort_order: number }>(rows: T[]) => [...rows].sort((a, b) => a.sort_order - b.sort_order);
    const checkProduct = (values: Values) => {
      checkPrice(values);
      if (values.category_id && !s.categories.some((c) => c.id === values.category_id)) refuse(['category_id']);
      if (values.brand_id && !s.brands.some((b) => b.id === values.brand_id)) refuse(['brand_id']);
      if (values.images) values.images = (values.images as { path: string }[]).map((p) => ({ ...p, url: urlOf(p.path) }));
    };
    const preparePost = (values: Values, old?: ContentPost) => {
      if (values.blocks) {
        const blocks = withUrl(values.blocks as BlockIn[]);
        Object.assign(values, { blocks, read_minutes: minutes(blocks) });
      }
      if ('cover_image_path' in values) values.cover_image_url = values.cover_image_path ? urlOf(values.cover_image_path as string) : null;
      if (values.status === POST_STATUS.published && !old?.published_at) values.published_at = now().toISOString();
    };
    const checkWindow = (row: Values) => {
      if (row.starts_at && row.ends_at && Date.parse(row.ends_at as string) <= Date.parse(row.starts_at as string)) refuse(['ends_at'], 'must be after the start');
    };

    return {
      listStoreTools: async () => (read(), item(byOrder(s.tools))),
      updateStoreTool: async (id, body) => {
        manage();
        const row = find(s.tools, id);
        const values = check(TOOL, body);
        freeSlug(s.tools, values, id);
        const next = { ...row, ...values };
        if (next.state === 'live' && !productKeys().includes(next.product_key ?? '')) refuse(['state']);
        if ('image_path' in values) values.image_url = values.image_path ? urlOf(values.image_path as string) : null;
        return item(change(row, values));
      },
      listStoreCategories: async () => (read(), item(byOrder(s.categories))),
      createStoreCategory: async (body) => {
        manage();
        const values = check(CATEGORY, body, ['name', 'slug']);
        freeSlug(s.categories, values);
        return item(insert(s.categories, 'category', { sort_order: 0, is_active: true, ...values }));
      },
      updateStoreCategory: async (id, body) => {
        manage();
        const row = find(s.categories, id);
        const values = check(CATEGORY, body);
        freeSlug(s.categories, values, id);
        return item(change(row, values));
      },
      listStoreBrands: async () => (read(), item(byOrder(s.brands))),
      createStoreBrand: async (body) => {
        manage();
        const values = check(BRAND, body, ['name', 'slug']);
        freeSlug(s.brands, values);
        return item(insert(s.brands, 'brand', { sort_order: 0, is_active: true, country_code: null, ...values }));
      },
      updateStoreBrand: async (id, body) => {
        manage();
        const row = find(s.brands, id);
        const values = check(BRAND, body);
        freeSlug(s.brands, values, id);
        return item(change(row, values));
      },
      listStoreProducts: async (params) => (read(), page(byOrder(s.products), params)),
      createStoreProduct: async (body) => {
        manage();
        const values = check(PRODUCT, body, ['slug', 'name', 'category_id']);
        freeSlug(s.products, values);
        checkProduct(values);
        return item(insert(s.products, 'product', { currency: 'INR', ...values }));
      },
      updateStoreProduct: async (id, body) => {
        manage();
        const row = find(s.products, id);
        const values = check(PRODUCT, body);
        freeSlug(s.products, values, id);
        checkProduct(values);
        return item(change(row, values));
      },
      listPosts: async (params) => (read(), page([...s.posts].sort((a, b) => b.created_at.localeCompare(a.created_at)), params)),
      createPost: async (body) => {
        const operator = manage();
        const values = check(POST, body, ['kind', 'slug', 'title', 'summary', 'topic']);
        freeSlug(s.posts, values);
        preparePost(values);
        return item(insert(s.posts, 'post', { published_at: null, created_by_operator_id: operator.id, ...values }));
      },
      getPost: async (id) => (read(), item(find(s.posts, id))),
      updatePost: async (id, body) => {
        manage();
        const row = find(s.posts, id);
        const values = check(POST, body);
        freeSlug(s.posts, values, id);
        preparePost(values, row);
        return item(change(row, values));
      },
      deletePost: async (id) => {
        manage();
        if (find(s.posts, id).status === POST_STATUS.published) {
          throw new PlatformApiError(409, { code: 'CONFLICT', message: 'Unpublish this article first.' });
        }
        s.posts = s.posts.filter((p) => p.id !== id);
        return item(null);
      },
      listSiteItems: async () => (read(), item(byOrder(s.siteItems))),
      createSiteItem: async (body) => {
        manage();
        const values = check(SITE_ITEM, body, ['kind', 'title']);
        checkWindow(values);
        return item(insert(s.siteItems, 'site-item', values));
      },
      updateSiteItem: async (id, body) => {
        manage();
        const row = find(s.siteItems, id);
        const values = check(SITE_ITEM, body);
        checkWindow({ ...row, ...values });
        return item(change(row, values));
      },
      deleteSiteItem: async (id) => {
        manage();
        find(s.siteItems, id);
        s.siteItems = s.siteItems.filter((r) => r.id !== id);
        return item(null);
      },
      uploadStoreImage: async (file, onProgress) => {
        manage();
        if (!(IMAGE_TYPES as readonly string[]).includes(file.type) || file.size > IMAGE_MAX_BYTES) refuse(['file']);
        for (const percent of [25, 60, 100]) {
          onProgress?.(percent);
          if (typeof window !== 'undefined') await new Promise((resolve) => setTimeout(resolve, 120));
        }
        const path = `uploads/${newId('image')}.${file.type.split('/')[1]}`;
        uploads.set(path, URL.createObjectURL(file));
        return item({ path, url: urlOf(path) });
      },
      getNewsletterCount: async () => (read(), item({ ...s.newsletter })),
    };
  }
}
