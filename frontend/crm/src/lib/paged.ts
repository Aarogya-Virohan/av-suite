import { apiClient } from './api-client';

/** Largest page the API serves (backend `limit` maximum). */
export const MAX_PAGE_SIZE = 500;

export interface Page<T> {
  items: T[];
  total: number;
}

type Params = Record<string, string | number | boolean | undefined | null>;

/** Reads `{ items, total }` out of the list envelopes the API uses. */
export function readPage<T>(data: any): Page<T> {
  const body = data?.items !== undefined || data?.total !== undefined ? data : data?.data ?? data;
  const raw = Array.isArray(body) ? body : body?.items ?? [];
  const items: T[] = Array.isArray(raw) ? raw : [];
  const total = typeof body?.total === 'number' ? body.total : items.length;
  return { items, total };
}

/** One page of a list endpoint, with the total the server counted. */
export async function fetchPage<T>(path: string, params: Params, offset: number, limit: number): Promise<Page<T>> {
  const clean: Params = {};
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '') clean[k] = v;
  const res = await apiClient.get(path, { params: { ...clean, offset, limit } });
  return readPage<T>(res.data);
}

/**
 * Every row of a list, page by page, for screens that need the whole set
 * (kanban, totals, pickers). Never stops at the first page: the old calls
 * silently dropped everything after the API's default 100.
 */
export async function fetchAllPages<T>(path: string, params: Params = {}): Promise<T[]> {
  const all: T[] = [];
  for (let guard = 0; guard < 200; guard++) {
    const { items, total } = await fetchPage<T>(path, params, all.length, MAX_PAGE_SIZE);
    all.push(...items);
    if (items.length === 0 || all.length >= total) break;
  }
  return all;
}
