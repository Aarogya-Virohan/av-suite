import { isPlatformApiError, errorMessage } from '@/lib/platform-api/errors';
import { INVALID_DATE } from '@/lib/dates';
import {
  POST_STATUS,
  STORE_LIMITS,
  STORE_SLUG,
  type ContentPost,
  type ContentPostFields,
  type PostKind,
  type SiteItemKind,
  type StockState,
  type StoreBrand,
  type StoreBrandFields,
  type StoreProduct,
  type StoreProductFields,
  type StoreSiteItem,
  type StoreSiteItemFields,
  type StoreTool,
  type StoreToolUpdate,
  type ToolState,
} from '@/lib/platform-api/types';
import { listItems, newKey, toBlockIn, toEditorBlock, type EditorBlock, type Picture } from './blocks';
import { fromIst, toIst, type IstParts } from './ist';
import { paiseToRupees, priceValues } from './money';

/*
 * Form values (text as typed) to request bodies. Pure, so the tests can prove
 * what is sent. Rows are keyed "specs.0", "blocks.3" in an Errors map.
 */
export type Errors = Record<string, string>;
export type Result<T> = { errors: Errors; body: T };

const REQUIRED = 'This is required.';
const orNull = (text: string) => text.trim() || null;
const slugProblem = (slug: string, max: number) => {
  if (!slug.trim()) return REQUIRED;
  return slug.trim().length <= max && STORE_SLUG.test(slug.trim()) ? null : 'Use small letters, numbers and single hyphens, for example desk-habits.';
};
const orderProblem = (order: string) => (/^-?\d{1,9}$/.test(order.trim()) ? null : 'Enter a whole number.');

/** Collects the first message per key. */
function collect(...entries: [string, string | false | null | undefined][]): Errors {
  const errors: Errors = {};
  for (const [key, message] of entries) if (message && !errors[key]) errors[key] = message;
  return errors;
}

/** Fields that differ from the saved row. Used for every update, so a field nobody touched is never sent. */
export function changedFields<T extends object>(saved: T, next: T): Partial<T> {
  return Object.fromEntries(Object.entries(next).filter(([key, value]) => JSON.stringify(value) !== JSON.stringify((saved as Record<string, unknown>)[key]))) as Partial<T>;
}

/** Like changedFields, but the three price values stay together. */
export function changedProduct(saved: StoreProductFields, next: StoreProductFields): Partial<StoreProductFields> {
  const changes = changedFields(saved, next);
  if ('price_paise' in changes || 'gst_rate' in changes || 'total_paise' in changes) {
    changes.price_paise = next.price_paise;
    changes.gst_rate = next.gst_rate;
    changes.total_paise = next.total_paise;
  }
  return changes;
}

/** Puts a server error next to its field. `known` lists the fields this form shows. */
export function serverErrors(error: unknown, known: readonly string[]): { fields: Errors; general: string | null } {
  if (isPlatformApiError(error)) {
    const place = error.path ?? (error.field ? [error.field] : []);
    if (place.length > 0 && known.includes(String(place[0]))) {
      const key = typeof place[1] === 'number' ? `${place[0]}.${place[1]}` : String(place[0]);
      return { fields: { [key]: error.path ? plainMessage(error.message) : error.message }, general: 'Not saved yet. Please check the marked field.' };
    }
    if (error.status === 422) return { fields: {}, general: 'Not saved yet. Some values need a second look.' };
  }
  return { fields: {}, general: errorMessage(error) };
}

/** Validation texts name the database column; under the field it is enough to say what to do. */
function plainMessage(message: string): string {
  if (/required/.test(message)) return REQUIRED;
  if (/too long/.test(message)) return 'This is too long.';
  if (/out of range/.test(message)) return 'This number is outside the allowed range.';
  if (/after/.test(message)) return 'The end must be after the start.';
  return 'Please check this value.';
}

export interface PairRow {
  key: string;
  first: string;
  second: string;
}
const pair = (first: string, second: string): PairRow => ({ key: newKey(), first, second });
export const newPair = () => pair('', '');
const pairErrors = (name: string, rows: PairRow[]): [string, string | false][] =>
  rows.map((row, i) => [`${name}.${i}`, (!row.first.trim() || !row.second.trim()) && 'Fill in both fields or remove this row.']);

/* ---------------- Tools ---------------- */

export interface ToolForm {
  name: string;
  verb: string;
  summary: string;
  outcomes: PairRow[];
  picture: Picture | null;
  is_dark: boolean;
  state: ToolState;
  sort_order: string;
  seo_title: string;
  seo_description: string;
}

export function toolForm(tool: StoreTool): ToolForm {
  return {
    name: tool.name,
    verb: tool.verb ?? '',
    summary: tool.summary,
    outcomes: tool.outcomes.map((o) => pair(o.title, o.text)),
    picture: tool.image_path ? { path: tool.image_path, url: tool.image_url ?? '' } : null,
    is_dark: tool.is_dark,
    state: tool.state,
    sort_order: String(tool.sort_order),
    seo_title: tool.seo_title ?? '',
    seo_description: tool.seo_description ?? '',
  };
}

export function toolBody(form: ToolForm): Result<StoreToolUpdate> {
  return {
    errors: collect(['name', !form.name.trim() && REQUIRED], ['sort_order', orderProblem(form.sort_order)], ...pairErrors('outcomes', form.outcomes)),
    body: {
      name: form.name.trim(),
      verb: orNull(form.verb),
      summary: form.summary.trim(),
      outcomes: form.outcomes.map((o) => ({ title: o.first.trim(), text: o.second.trim() })),
      image_path: form.picture?.path ?? null,
      is_dark: form.is_dark,
      state: form.state,
      sort_order: Number(form.sort_order),
      seo_title: orNull(form.seo_title),
      seo_description: orNull(form.seo_description),
    },
  };
}

/** A tool can only go live when it is linked to a product of the platform. */
export const canGoLive = (tool: Pick<StoreTool, 'product_key'>) => !!tool.product_key;

/* ---------------- Categories and brands ---------------- */

export interface GroupForm {
  name: string;
  slug: string;
  sort_order: string;
  is_active: boolean;
  country_code: string;
}

export function groupForm(row?: Partial<StoreBrand>): GroupForm {
  return {
    name: row?.name ?? '',
    slug: row?.slug ?? '',
    sort_order: String(row?.sort_order ?? 0),
    is_active: row?.is_active ?? true,
    country_code: row?.country_code ?? '',
  };
}

export function groupBody(form: GroupForm, withCountry: boolean): Result<StoreBrandFields> {
  const country = form.country_code.trim().toUpperCase();
  const body = { name: form.name.trim(), slug: form.slug.trim(), sort_order: Number(form.sort_order), is_active: form.is_active };
  return {
    errors: collect(
      ['name', !form.name.trim() && REQUIRED],
      ['slug', slugProblem(form.slug, 120)],
      ['sort_order', orderProblem(form.sort_order)],
      ['country_code', withCountry && country !== '' && !/^[A-Z]{2}$/.test(country) && 'Use the two-letter country code, for example IN.'],
    ),
    // A category has no country, so the field is left out there.
    body: (withCountry ? { ...body, country_code: country || null } : body) as StoreBrandFields,
  };
}

/* ---------------- Equipment ---------------- */

export interface ProductImageRow extends Picture {
  key: string;
  alt: string;
}
export interface ProductForm {
  name: string;
  slug: string;
  category_id: string;
  brand_id: string;
  summary: string;
  description: string;
  price: string;
  gst: string;
  hsn_code: string;
  images: ProductImageRow[];
  specs: PairRow[];
  stock_state: StockState;
  is_published: boolean;
  sort_order: string;
  seo_title: string;
  seo_description: string;
}

export function productForm(product?: StoreProduct): ProductForm {
  return {
    name: product?.name ?? '',
    slug: product?.slug ?? '',
    category_id: product?.category_id ?? '',
    brand_id: product?.brand_id ?? '',
    summary: product?.summary ?? '',
    description: product?.description ?? '',
    price: paiseToRupees(product?.price_paise ?? null),
    gst: product?.gst_rate == null ? '' : String(product.gst_rate),
    hsn_code: product?.hsn_code ?? '',
    images: (product?.images ?? []).map((i) => ({ ...i, key: newKey() })),
    specs: (product?.specs ?? []).map((s) => pair(s.label, s.value)),
    stock_state: product?.stock_state ?? 'in_stock',
    is_published: product?.is_published ?? false,
    sort_order: String(product?.sort_order ?? 0),
    seo_title: product?.seo_title ?? '',
    seo_description: product?.seo_description ?? '',
  };
}

export function productBody(form: ProductForm): Result<StoreProductFields> {
  const price = priceValues(form.price, form.gst);
  return {
    errors: collect(
      ['name', !form.name.trim() && REQUIRED],
      ['slug', slugProblem(form.slug, 160)],
      ['category_id', !form.category_id && 'Choose a category.'],
      [price.ok ? '' : price.field, !price.ok && price.message],
      ['sort_order', orderProblem(form.sort_order)],
      ...pairErrors('specs', form.specs),
    ),
    body: {
      name: form.name.trim(),
      slug: form.slug.trim(),
      category_id: form.category_id,
      brand_id: form.brand_id || null,
      summary: orNull(form.summary),
      description: orNull(form.description),
      ...(price.ok ? price.values : { price_paise: null, gst_rate: null, total_paise: null }),
      hsn_code: orNull(form.hsn_code),
      images: form.images.map((i) => ({ path: i.path, alt: i.alt.trim() })),
      specs: form.specs.map((s) => ({ label: s.first.trim(), value: s.second.trim() })),
      stock_state: form.stock_state,
      is_published: form.is_published,
      sort_order: Number(form.sort_order),
      seo_title: orNull(form.seo_title),
      seo_description: orNull(form.seo_description),
    },
  };
}

/* ---------------- Articles ---------------- */

export interface ArticleForm {
  kind: PostKind;
  title: string;
  slug: string;
  summary: string;
  topic: string;
  reader: string;
  author_name: string;
  cover: Picture | null;
  cover_alt: string;
  blocks: EditorBlock[];
  questions: PairRow[];
  seo_title: string;
  seo_description: string;
}

export function articleForm(post?: ContentPost): ArticleForm {
  return {
    kind: post?.kind ?? 'article',
    title: post?.title ?? '',
    slug: post?.slug ?? '',
    summary: post?.summary ?? '',
    topic: post?.topic ?? '',
    reader: post?.reader ?? '',
    author_name: post?.author_name ?? '',
    cover: post?.cover_image_path ? { path: post.cover_image_path, url: post.cover_image_url ?? '' } : null,
    cover_alt: post?.cover_alt ?? '',
    blocks: (post?.blocks ?? []).map(toEditorBlock),
    questions: (post?.questions ?? []).map((q) => pair(q.question, q.answer)),
    seo_title: post?.seo_title ?? '',
    seo_description: post?.seo_description ?? '',
  };
}

export const isWebUrl = (url: string) => /^https?:\/\/[^\s\\/]+[^\s\\]*$/i.test(url.trim()) && url.trim().length <= STORE_LIMITS.url;
const URL_HINT = 'Enter a web address that starts with http:// or https://';

function blockProblem(block: EditorBlock): string | null {
  if (block.type === 'image') return block.picture ? null : 'Add a picture or remove this block.';
  if (block.type === 'list') {
    const count = listItems(block.text).length;
    if (count === 0) return 'Write at least one line or remove this block.';
    return count > STORE_LIMITS.list ? `A list can have up to ${STORE_LIMITS.list} lines.` : null;
  }
  if (!block.text.trim() || (block.type === 'note' && !block.title.trim())) return 'Fill in this block or remove it.';
  return block.type === 'link' && !isWebUrl(block.url) ? URL_HINT : null;
}

/** Content of the article. The status travels separately, with Publish and Unpublish. */
export function articleBody(form: ArticleForm): Result<Omit<ContentPostFields, 'status'>> {
  return {
    errors: collect(
      ['title', !form.title.trim() && REQUIRED],
      ['slug', slugProblem(form.slug, 160)],
      ['summary', !form.summary.trim() && REQUIRED],
      ['topic', !form.topic.trim() && REQUIRED],
      ...form.blocks.map((b, i): [string, string | null] => [`blocks.${i}`, blockProblem(b)]),
      ...pairErrors('questions', form.questions),
    ),
    body: {
      kind: form.kind,
      title: form.title.trim(),
      slug: form.slug.trim(),
      summary: form.summary.trim(),
      topic: form.topic.trim(),
      reader: orNull(form.reader),
      author_name: orNull(form.author_name),
      cover_image_path: form.cover?.path ?? null,
      cover_alt: orNull(form.cover_alt),
      blocks: form.blocks.map(toBlockIn),
      questions: form.questions.map((q) => ({ question: q.first.trim(), answer: q.second.trim() })),
      seo_title: orNull(form.seo_title),
      seo_description: orNull(form.seo_description),
    },
  };
}

export const isPublished = (post: Pick<ContentPost, 'status'> | null | undefined) => post?.status === POST_STATUS.published;

/* ---------------- Links and banners ---------------- */

export interface SiteItemForm {
  kind: SiteItemKind;
  title: string;
  text: string;
  url: string;
  button_label: string;
  starts: IstParts;
  ends: IstParts;
  is_active: boolean;
  sort_order: string;
}

export function siteItemForm(row?: StoreSiteItem): SiteItemForm {
  return {
    kind: row?.kind ?? 'website',
    title: row?.title ?? '',
    text: row?.text ?? '',
    url: row?.url ?? '',
    button_label: row?.button_label ?? '',
    starts: toIst(row?.starts_at ?? null),
    ends: toIst(row?.ends_at ?? null),
    is_active: row?.is_active ?? false,
    sort_order: String(row?.sort_order ?? 0),
  };
}

export function siteItemBody(form: SiteItemForm): Result<StoreSiteItemFields> {
  const starts_at = fromIst(form.starts, '00:00');
  const ends_at = fromIst(form.ends, '23:59');
  const badDate = 'Enter the date as dd/mm/yyyy.';
  return {
    errors: collect(
      ['title', !form.title.trim() && REQUIRED],
      ['url', form.url.trim() !== '' && !isWebUrl(form.url) && URL_HINT],
      ['starts_at', form.starts.day === INVALID_DATE && badDate],
      ['ends_at', form.ends.day === INVALID_DATE && badDate],
      ['ends_at', !!starts_at && !!ends_at && Date.parse(ends_at) <= Date.parse(starts_at) && 'The end must be after the start.'],
      ['sort_order', orderProblem(form.sort_order)],
    ),
    body: {
      kind: form.kind,
      title: form.title.trim(),
      text: orNull(form.text),
      url: orNull(form.url),
      button_label: orNull(form.button_label),
      starts_at,
      ends_at,
      is_active: form.is_active,
      sort_order: Number(form.sort_order),
    },
  };
}
