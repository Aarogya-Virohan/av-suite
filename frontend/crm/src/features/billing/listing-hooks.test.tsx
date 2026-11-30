import React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { renderHook, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

vi.mock('../../lib/api-client', () => ({ apiClient: { get: vi.fn() } }));

import { apiClient } from '../../lib/api-client';
import { useInvoices, useInvoicesPage, usePaymentsPage } from './api';
import { useLeads, useLeadsPage } from '../leads/api';

const get = apiClient.get as unknown as ReturnType<typeof vi.fn>;

function wrapper() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return ({ children }: { children: React.ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

function serve(n: number) {
  const rows = Array.from({ length: n }, (_, i) => ({ id: `x${i}` }));
  get.mockImplementation(async (_path: string, cfg: { params: { offset: number; limit: number } }) => ({
    data: { items: rows.slice(cfg.params.offset, cfg.params.offset + cfg.params.limit), total: n },
  }));
}

describe('paged list hooks', () => {
  beforeEach(() => {
    get.mockReset();
  });

  it('invoice page 3 of 10 asks for offset 20 and carries the server total', async () => {
    serve(57);
    const { result } = renderHook(() => useInvoicesPage({ page: 3, pageSize: 10, search: ' INV-12 ' }), { wrapper: wrapper() });
    await waitFor(() => expect(result.current.data).toBeTruthy());
    expect(get).toHaveBeenCalledWith('/invoices', { params: { search: 'INV-12', offset: 20, limit: 10 } });
    expect(result.current.data?.total).toBe(57);
    expect(result.current.data?.items).toHaveLength(10);
  });

  it('payments page has no search param when the box is empty', async () => {
    serve(5);
    const { result } = renderHook(() => usePaymentsPage({ page: 1, pageSize: 25, search: '' }), { wrapper: wrapper() });
    await waitFor(() => expect(result.current.data).toBeTruthy());
    expect(get).toHaveBeenCalledWith('/payments', { params: { offset: 0, limit: 25 } });
  });

  it("a patient's invoices are asked for by patient_id and read through every page", async () => {
    serve(620);
    const { result } = renderHook(() => useInvoices(true, { patientId: 'p-9' }), { wrapper: wrapper() });
    await waitFor(() => expect(result.current.data).toBeTruthy());
    expect(result.current.data).toHaveLength(620);
    expect(get.mock.calls[0][1].params.patient_id).toBe('p-9');
  });

  it('the lead board reads past 500 leads, the list page reads 25 at a time', async () => {
    serve(731);
    const all = renderHook(() => useLeads(undefined, true), { wrapper: wrapper() });
    await waitFor(() => expect(all.result.current.data).toBeTruthy());
    expect(all.result.current.data).toHaveLength(731);
    get.mockClear();
    const page = renderHook(() => useLeadsPage({ page: 2, pageSize: 25, search: 'neha' }), { wrapper: wrapper() });
    await waitFor(() => expect(page.result.current.data).toBeTruthy());
    expect(get).toHaveBeenCalledWith('/leads', { params: { search: 'neha', offset: 25, limit: 25 } });
    expect(page.result.current.data?.total).toBe(731);
  });
});
