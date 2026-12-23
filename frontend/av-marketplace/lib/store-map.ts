// Turns the answers of the public store API (snake_case, see
// docs/marketplace/API_CONTRACT.md) into the types the components use.
// An entry without its required fields is left out; it never breaks a page.
import type { PostBlock, SiteItem, SiteItems, StoreImage, StorePost, StorePostDetail, StoreProduct, StoreTool } from './store-types';
import { isRecord, safeUrl, text, type Json } from './values';

function rows<T>(value: unknown, map: (row: Json) => T | null): T[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((row) => {
    const mapped = isRecord(row) ? map(row) : null;
    return mapped === null ? [] : [mapped];
  });
}

/** A picture address is http(s) or a file bundled with the website (/store/name). */
export function mapImage(value: unknown): StoreImage | null {
  if (!isRecord(value) || typeof value.url !== 'string') return null;
  const url = /^\/store\/[^/\\]+$/.test(value.url) ? value.url : safeUrl(value.url);
  return url ? { url, alt: text(value.alt) ?? '' } : null;
}

export function mapTools(data: unknown): StoreTool[] {
  return rows(data, (row) => {
    const slug = text(row.slug);
    const name = text(row.name);
    if (!slug || !name || (row.state !== 'live' && row.state !== 'coming_soon')) return null;
    return {
      slug,
      name,
      productKey: text(row.product_key),
      verb: text(row.verb) ?? '',
      summary: text(row.summary) ?? '',
      group: row.group === 'management' ? 'management' : 'clinical',
      image: mapImage(row.image),
      dark: row.dark === true,
      comingSoon: row.state === 'coming_soon',
      outcomes: rows(row.outcomes, (entry) => {
        const title = text(entry.title);
        return title ? { title, text: text(entry.text) ?? '' } : null;
      }),
      seoTitle: text(row.seo_title),
      seoDescription: text(row.seo_description),
      price: null,
    };
  });
}

const BRAND_GROUP = { indian: 'Indian brands', international: 'International brands' } as const;

export function mapEquipment(data: unknown): StoreProduct[] {
  if (!isRecord(data)) return [];
  const categories = new Map(rows(data.categories, (row) => [text(row.slug), text(row.name)] as const));
  const origins = new Map(rows(data.brands, (row) => [text(row.slug), row.origin] as const));
  return rows(data.products, (row) => {
    const slug = text(row.slug);
    const name = text(row.name);
    if (!slug || !name) return null;
    const origin = origins.get(text(row.brand));
    return {
      slug,
      name,
      category: categories.get(text(row.category)) ?? '',
      brand: origin === 'indian' || origin === 'international' ? BRAND_GROUP[origin] : null,
      image: mapImage(row.image),
    };
  });
}

function mapPost(row: Json): StorePost | null {
  const slug = text(row.slug);
  const title = text(row.title);
  if (!slug || !title) return null;
  return {
    slug,
    title,
    summary: text(row.summary) ?? '',
    topic: text(row.topic) ?? '',
    reader: text(row.reader),
    author: text(row.author_name),
    minutes: typeof row.minutes === 'number' ? row.minutes : 1,
    image: mapImage(row.image),
    publishedAt: text(row.published_at) ?? '',
  };
}

export const mapPosts = (data: unknown): StorePost[] => rows(data, mapPost);

function mapBlock(row: Json): PostBlock | null {
  const words = text(row.text);
  switch (row.type) {
    case 'heading': return words ? { type: 'heading', text: words } : null;
    case 'text': return words ? { type: 'text', text: words } : null;
    case 'list': {
      const items = Array.isArray(row.items) ? row.items.filter((item): item is string => text(item) !== null) : [];
      return items.length ? { type: 'list', items } : null;
    }
    case 'note': return words ? { type: 'note', title: text(row.title) ?? '', text: words } : null;
    case 'image': {
      const image = mapImage(row);
      return image ? { type: 'image', image } : null;
    }
    case 'link': {
      const url = safeUrl(row.url);
      // An address we cannot use stays readable as plain text.
      if (!words) return null;
      return url ? { type: 'link', text: words, url } : { type: 'text', text: words };
    }
    default: return null;
  }
}

export function mapPostDetail(data: unknown): StorePostDetail | null {
  if (!isRecord(data)) return null;
  const post = mapPost(data);
  return post && {
    ...post,
    blocks: rows(data.blocks, mapBlock),
    questions: rows(data.questions, (row) => {
      const question = text(row.question);
      const answer = text(row.answer);
      return question && answer ? { question, answer } : null;
    }),
    seoTitle: text(data.seo_title),
    seoDescription: text(data.seo_description),
  };
}

export function mapSiteItems(data: unknown): SiteItems {
  const items = (value: unknown): SiteItem[] => rows(value, (row) => {
    const title = text(row.title);
    return title ? { title, text: text(row.text), url: safeUrl(row.url), buttonLabel: text(row.button_label) } : null;
  });
  return isRecord(data) ? { websites: items(data.websites), banners: items(data.banners) } : { websites: [], banners: [] };
}
