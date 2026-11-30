import { describe, expect, it, vi, beforeEach } from 'vitest';

vi.mock('./api-client', () => ({ apiClient: { get: vi.fn() } }));

import { apiClient } from './api-client';
import { fetchAllPages, fetchPage, MAX_PAGE_SIZE, readPage } from './paged';

const get = apiClient.get as unknown as ReturnType<typeof vi.fn>;

/** A fake list endpoint over `n` rows that honours offset / limit like the API. */
function serve(n: number) {
  const rows = Array.from({ length: n }, (_, i) => ({ id: `r${i}` }));
  get.mockImplementation(async (...args: unknown[]) => {
    const { params } = args[1] as { params: { offset: number; limit: number } };
    return {
      data: { items: rows.slice(params.offset, params.offset + params.limit), total: n, offset: params.offset, limit: params.limit },
    };
  });
}

describe('readPage', () => {
  it('reads the flat envelope, the data envelope and a bare array', () => {
    expect(readPage({ items: [{ id: 'a' }], total: 7 })).toEqual({ items: [{ id: 'a' }], total: 7 });
    expect(readPage({ data: { items: [{ id: 'a' }], total: 3 } })).toEqual({ items: [{ id: 'a' }], total: 3 });
    expect(readPage([{ id: 'a' }, { id: 'b' }])).toEqual({ items: [{ id: 'a' }, { id: 'b' }], total: 2 });
    expect(readPage(undefined)).toEqual({ items: [], total: 0 });
  });
});

describe('fetchPage', () => {
  beforeEach(() => {
    get.mockReset();
  });

  it('sends offset and limit and drops empty params', async () => {
    serve(30);
    const page = await fetchPage('/invoices', { search: '', status: undefined, patient_id: 'p1' }, 10, 10);
    expect(get).toHaveBeenCalledWith('/invoices', { params: { patient_id: 'p1', offset: 10, limit: 10 } });
    expect(page.items.map((r: any) => r.id)).toEqual(Array.from({ length: 10 }, (_, i) => `r${i + 10}`));
    expect(page.total).toBe(30);
  });

  it('walking the pages gives every row once: no repeat, no skip', async () => {
    serve(23);
    const seen: string[] = [];
    for (let page = 1; page <= 3; page++) {
      const r = await fetchPage<{ id: string }>('/leads', {}, (page - 1) * 10, 10);
      seen.push(...r.items.map((x) => x.id));
    }
    expect(seen).toHaveLength(23);
    expect(new Set(seen).size).toBe(23);
  });
});

describe('fetchAllPages', () => {
  beforeEach(() => {
    get.mockReset();
  });

  it('does not stop at the first 100 or 500 rows', async () => {
    serve(1234);
    const all = await fetchAllPages<{ id: string }>('/leads');
    expect(all).toHaveLength(1234);
    expect(new Set(all.map((r) => r.id)).size).toBe(1234);
    expect(get).toHaveBeenCalledTimes(3);
    expect(get.mock.calls[0][1].params.limit).toBe(MAX_PAGE_SIZE);
  });

  it('makes one call for a small list and none extra for an empty one', async () => {
    serve(4);
    expect(await fetchAllPages('/payments')).toHaveLength(4);
    expect(get).toHaveBeenCalledTimes(1);
    get.mockReset();
    serve(0);
    expect(await fetchAllPages('/payments')).toEqual([]);
    expect(get).toHaveBeenCalledTimes(1);
  });
});
