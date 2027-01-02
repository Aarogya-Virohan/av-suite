// Reads the public store API on the server (docs/marketplace/API_CONTRACT.md).
import 'server-only';
import { connection } from 'next/server';
import { cache } from 'react';
import { mapEquipment, mapPostDetail, mapPosts, mapSiteItems, mapTools } from '../store-map';
import type { SiteItems, StorePost, StorePostDetail, StoreProduct, StoreTool } from '../store-types';
import { mapPrices, toolPrice, type PriceRow } from '../prices';
import { isRecord } from '../values';
import { getBackendApiUrl, readJson } from './backend';

const CACHE_SECONDS = 300;
const TIMEOUT_MS = 4000;
/** After a failed call the same list is not asked for again for this long. */
const PAUSE_MS = 30_000;
const pausedUntil = new Map<string, number>();

type Answer = { status: number; data: unknown };

async function read(path: string): Promise<Answer> {
  // Pages are made when somebody asks for them, so a build needs no API.
  await connection();
  try {
    // Only a 200 answer is kept by the data cache.
    const response = await fetch(getBackendApiUrl(path), {
      headers: { Accept: 'application/json' },
      next: { revalidate: CACHE_SECONDS },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    const payload = await readJson(response);
    return { status: response.status, data: isRecord(payload) ? payload.data : null };
  } catch {
    return { status: 0, data: null };
  }
}

/** One of the fixed lists. null = it could not be loaded. */
const readList = cache(async (path: string): Promise<unknown> => {
  await connection();
  if ((pausedUntil.get(path) ?? 0) > Date.now()) return null;
  const { status, data } = await read(path);
  if (status === 200 && data !== null && data !== undefined) return data;
  pausedUntil.set(path, Date.now() + PAUSE_MS);
  return null;
});

const STORE = 'marketplace/public/store';

/** Empty while online payment is off: the API then answers 503. */
export const getPrices = cache(async (): Promise<PriceRow[]> => mapPrices(await readList('subscriptions/public/tool-prices')));

export const getTools = cache(async (): Promise<StoreTool[] | null> => {
  const [data, prices] = await Promise.all([readList(`${STORE}/tools`), getPrices()]);
  return data === null ? null : mapTools(data).map((tool) => ({ ...tool, price: toolPrice(prices, tool.productKey) }));
});

export const getEquipment = cache(async (): Promise<StoreProduct[] | null> => {
  const data = await readList(`${STORE}/equipment`);
  return data === null ? null : mapEquipment(data);
});

export const getPosts = cache(async (): Promise<StorePost[] | null> => {
  const data = await readList(`${STORE}/posts`);
  return data === null ? null : mapPosts(data);
});

export const getSiteItems = cache(async (): Promise<SiteItems | null> => {
  const data = await readList(`${STORE}/site-items`);
  return data === null ? null : mapSiteItems(data);
});

/** 'missing' = there is no such article. null = it could not be loaded. */
export const getPost = cache(async (slug: string): Promise<StorePostDetail | 'missing' | null> => {
  if (!/^[a-z0-9]+(-[a-z0-9]+)*$/.test(slug) || slug.length > 160) return 'missing';
  const { status, data } = await read(`${STORE}/posts/${slug}`);
  if (status === 200) return mapPostDetail(data);
  if (status !== 404) return null;
  // Until the API has its store routes every path answers 404. Then the list is missing too.
  return (await getPosts()) === null ? null : 'missing';
});

/** STORE_LAUNCHED=true lets search engines in and hides the "sample content" labels. */
export async function isLaunched(): Promise<boolean> {
  await connection();
  return process.env.STORE_LAUNCHED === 'true';
}
