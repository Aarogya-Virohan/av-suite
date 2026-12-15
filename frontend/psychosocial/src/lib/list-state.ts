'use client';

import { useCallback, useRef } from 'react';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';

/*
 * Sort, filter, search and page of a list, kept in the URL (N1), so a reload,
 * the Back button and a shared link show the same rows. Only values that differ
 * from the defaults are written, and anything in the URL that is not on the
 * allowlist is ignored, so a hand-edited URL can never send an unknown sort key
 * or filter to the API.
 */

export type Order = 'asc' | 'desc';

export interface ListStateConfig {
  /** Keeps two lists on one page apart (`inv_sort`, `pay_sort`). */
  prefix?: string;
  /** Sort keys the API accepts. */
  sorts: readonly string[];
  defaultSort: string;
  defaultOrder: Order;
  /** Natural direction when a key is picked (amounts newest first, names A to Z). */
  orderFor?: Readonly<Record<string, Order>>;
  /** Filter name -> allowed values; `null` means free text (ids, dates). */
  filters?: Readonly<Record<string, readonly string[] | null>>;
  pageSizes?: readonly number[];
  defaultSize?: number;
}

export interface ListState {
  q: string;
  sort: string;
  order: Order;
  page: number;
  size: number;
  filters: Record<string, string>;
}

const DEFAULT_SIZES = [10, 25, 50, 100] as const;
const DATE = /^\d{4}-\d{2}-\d{2}$/;
const ID = /^[0-9a-fA-F-]{8,40}$/;

const name = (cfg: ListStateConfig, key: string) => (cfg.prefix ? `${cfg.prefix}_${key}` : key);

export function defaultSize(cfg: ListStateConfig): number {
  return cfg.defaultSize ?? (cfg.pageSizes ?? DEFAULT_SIZES)[0];
}

export function defaultListState(cfg: ListStateConfig): ListState {
  return { q: '', sort: cfg.defaultSort, order: cfg.defaultOrder, page: 1, size: defaultSize(cfg), filters: {} };
}

/** Order a sort key starts with when it is picked. */
export function orderForSort(cfg: ListStateConfig, sort: string): Order {
  return cfg.orderFor?.[sort] ?? (sort === cfg.defaultSort ? cfg.defaultOrder : 'asc');
}

function validFilter(cfg: ListStateConfig, key: string, value: string): boolean {
  const rule = cfg.filters?.[key];
  if (rule === undefined) return false;
  if (rule) return rule.includes(value);
  // free text: a date, or an id
  return key.endsWith('date') || key === 'from' || key === 'to' ? DATE.test(value) : ID.test(value);
}

export function parseListState(input: URLSearchParams | string, cfg: ListStateConfig): ListState {
  const params = typeof input === 'string' ? new URLSearchParams(input) : input;
  const state = defaultListState(cfg);
  state.q = (params.get(name(cfg, 'q')) ?? '').slice(0, 100);
  const sort = params.get(name(cfg, 'sort'));
  if (sort && cfg.sorts.includes(sort)) {
    state.sort = sort;
    state.order = orderForSort(cfg, sort);
  }
  const order = params.get(name(cfg, 'order'));
  if (order === 'asc' || order === 'desc') state.order = order;
  const page = Number(params.get(name(cfg, 'page')));
  if (Number.isInteger(page) && page >= 1 && page <= 100000) state.page = page;
  const size = Number(params.get(name(cfg, 'size')));
  if ((cfg.pageSizes ?? DEFAULT_SIZES).includes(size)) state.size = size;
  for (const key of Object.keys(cfg.filters ?? {})) {
    const value = params.get(name(cfg, key));
    if (value && validFilter(cfg, key, value)) state.filters[key] = value;
  }
  return state;
}

/** Writes `state` into `params`, leaving every other param alone and dropping defaults. */
export function writeListState(params: URLSearchParams, state: ListState, cfg: ListStateConfig): URLSearchParams {
  const out = new URLSearchParams(params);
  const set = (key: string, value: string | null) => {
    if (value) out.set(name(cfg, key), value);
    else out.delete(name(cfg, key));
  };
  set('q', state.q.trim() || null);
  set('sort', state.sort !== cfg.defaultSort ? state.sort : null);
  // Direction is written when it differs from what the chosen key starts with.
  set('order', state.order !== orderForSort(cfg, state.sort) ? state.order : null);
  set('page', state.page > 1 ? String(state.page) : null);
  set('size', state.size !== defaultSize(cfg) ? String(state.size) : null);
  for (const key of Object.keys(cfg.filters ?? {})) set(key, state.filters[key] || null);
  return out;
}

/** Number of things that differ from a fresh list (for the Clear button). */
export function activeCount(state: ListState, cfg: ListStateConfig): number {
  let n = state.q.trim() ? 1 : 0;
  if (state.sort !== cfg.defaultSort || state.order !== orderForSort(cfg, state.sort)) n += 1;
  n += Object.values(state.filters).filter(Boolean).length;
  return n;
}

/** API params for `state`: `sort` / `order` always sent, so the screen never depends on a server default. */
export function apiParams(state: ListState, cfg: ListStateConfig, extra: Record<string, string | undefined> = {}) {
  const params: Record<string, string | number | undefined> = {
    sort: state.sort,
    order: state.order,
    search: state.q.trim() || undefined,
  };
  for (const [k, v] of Object.entries(state.filters)) if (v) params[k] = v;
  for (const [k, v] of Object.entries(extra)) if (v) params[k] = v;
  return params;
}

export type ListPatch = Partial<Omit<ListState, 'filters'>> & { filters?: Record<string, string | undefined> };

/** Merges a patch; anything but a plain page change goes back to page 1. */
export function applyPatch(state: ListState, patch: ListPatch): ListState {
  const next: ListState = { ...state, filters: { ...state.filters } };
  let reset = false;
  if (patch.q !== undefined && patch.q !== state.q) {
    next.q = patch.q;
    reset = true;
  }
  if (patch.sort !== undefined && patch.sort !== state.sort) {
    next.sort = patch.sort;
    reset = true;
  }
  if (patch.order !== undefined && patch.order !== state.order) {
    next.order = patch.order;
    reset = true;
  }
  if (patch.size !== undefined && patch.size !== state.size) {
    next.size = patch.size;
    reset = true;
  }
  for (const [k, v] of Object.entries(patch.filters ?? {})) {
    if ((v ?? '') !== (state.filters[k] ?? '')) {
      if (v) next.filters[k] = v;
      else delete next.filters[k];
      reset = true;
    }
  }
  next.page = patch.page !== undefined ? patch.page : reset ? 1 : state.page;
  return next;
}

export interface ListController {
  state: ListState;
  /** Change sort, filters, search, size or page in one go (one URL update). */
  update: (patch: ListPatch) => void;
  /** Back to the defaults; other params on the page (tab, day) stay. */
  clear: () => void;
  active: number;
}

/** URL-backed state of one list. Needs a Suspense boundary above it (useSearchParams). */
export function useListState(cfg: ListStateConfig): ListController {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const current = searchParams.toString();
  // Two updates in one event (page size, then page 1) must build on each other.
  const pending = useRef(current);
  // eslint-disable-next-line react-hooks/refs -- copied unchanged from the CRM
  pending.current = current;
  const cfgRef = useRef(cfg);
  // eslint-disable-next-line react-hooks/refs -- copied unchanged from the CRM
  cfgRef.current = cfg;

  const state = parseListState(current, cfg);

  const commit = useCallback(
    (next: URLSearchParams) => {
      const qs = next.toString();
      pending.current = qs;
      router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
    },
    [router, pathname],
  );

  const update = useCallback(
    (patch: ListPatch) => {
      const c = cfgRef.current;
      const base = new URLSearchParams(pending.current);
      const next = writeListState(base, applyPatch(parseListState(base, c), patch), c);
      if (next.toString() !== base.toString()) commit(next); // nothing changed: no history entry, no refetch
    },
    [commit],
  );

  const clear = useCallback(() => {
    const c = cfgRef.current;
    commit(writeListState(new URLSearchParams(pending.current), defaultListState(c), c));
  }, [commit]);

  return { state, update, clear, active: activeCount(state, cfg) };
}
