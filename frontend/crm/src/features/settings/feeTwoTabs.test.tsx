import React from 'react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock('../../lib/api-client', () => ({
  apiClient: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() },
  apiErrorCode: (e: { apiErrorCode?: string } | null) => e?.apiErrorCode,
}));

import { toast } from 'sonner';
import { apiClient } from '../../lib/api-client';
import { FeeListPanel } from './components/FeeListPanel';

const api = apiClient as unknown as Record<'get' | 'post' | 'patch', ReturnType<typeof vi.fn>>;
const fee = { id: 'f1', clinic_id: 'c', name: 'Consultation', category: 'consultation', default_price: '500.00', price_editable: true, active: true, sort_order: 1, updated_at: 'v1' };
const MESSAGE = 'Someone else changed this in the meantime. Reload to see the new version.';
const conflict = () => Object.assign(new Error(MESSAGE), { apiErrorCode: 'CHANGED_ELSEWHERE' });
let server: Record<string, unknown>[] | Error;

async function edit() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><FeeListPanel canEdit /></QueryClientProvider>);
  fireEvent.click((await screen.findAllByRole('button', { name: 'Edit Consultation' }))[0]);
}
const field = (label: string) => screen.getByLabelText(label) as HTMLInputElement;
const type = (label: string, value: string) => fireEvent.change(field(label), { target: { value } });
const save = () => fireEvent.click(screen.getByRole('button', { name: 'Save Changes' }));
const closed = () => waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());

beforeEach(() => {
  vi.clearAllMocks();
  server = [fee];
  api.get.mockImplementation(async () => {
    if (server instanceof Error) throw server;
    return { data: server };
  });
  api.patch.mockResolvedValue({ data: fee });
});
afterEach(cleanup);

it('sends only what changed, with the version it was changed on', async () => {
  await edit();
  type('Default price (₹) *', '650');
  save();
  await closed();
  expect(api.patch.mock.calls).toEqual([['/settings/fee-items/f1', { default_price: '650.00', expected_updated_at: 'v1' }]]);
});

it('a double click is one request, so nobody blocks himself', async () => {
  await edit();
  type('Name *', 'Visit');
  save();
  save();
  await closed();
  expect(api.patch).toHaveBeenCalledTimes(1);
});

it('nothing changed (500 and 500.00 are the same): nothing is sent', async () => {
  await edit();
  type('Default price (₹) *', '500.00');
  save();
  await closed();
  expect(api.patch).not.toHaveBeenCalled();
});

it('changed elsewhere: says so, keeps the text, and Reload shows the new version', async () => {
  await edit();
  type('Default price (₹) *', '650');
  api.patch.mockRejectedValueOnce(conflict());
  save();
  expect(await screen.findByText(MESSAGE)).toBeTruthy();
  expect(field('Default price (₹) *').value).toBe('650');

  server = new Error('x');
  fireEvent.click(screen.getByRole('button', { name: 'Reload' }));
  await waitFor(() => expect(toast.error).toHaveBeenCalledWith('Could not load the fee item. Please try again.'));
  expect(field('Default price (₹) *').value).toBe('650');

  server = [{ ...fee, name: 'First visit', updated_at: 'v2' }];
  fireEvent.click(screen.getByRole('button', { name: 'Reload' }));
  await waitFor(() => expect(field('Name *').value).toBe('First visit'));
  expect(screen.queryByText(MESSAGE)).toBeNull();
  type('Default price (₹) *', '650');
  save();
  await closed();
  expect(api.patch).toHaveBeenLastCalledWith('/settings/fee-items/f1', { default_price: '650.00', expected_updated_at: 'v2' });
});

it('a fee that was removed elsewhere is said', async () => {
  await edit();
  type('Name *', 'Visit');
  api.patch.mockRejectedValueOnce(conflict());
  save();
  await screen.findByText(MESSAGE);
  server = [];
  fireEvent.click(screen.getByRole('button', { name: 'Reload' }));
  await waitFor(() => expect(toast.error).toHaveBeenCalledWith('This fee item is no longer in the list. It may have been removed.'));
  expect(field('Name *').value).toBe('Visit');
});

it('a new fee is sent whole, as before', async () => {
  api.post.mockResolvedValue({ data: fee });
  await edit();
  fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
  fireEvent.click(screen.getByRole('button', { name: 'Add Fee Item' }));
  type('Name *', 'Taping');
  type('Default price (₹) *', '200');
  fireEvent.click(screen.getAllByRole('button', { name: 'Add Fee Item' }).at(-1)!);
  await closed();
  expect(api.post.mock.calls).toEqual([['/settings/fee-items', { name: 'Taping', category: 'consultation', default_price: '200.00', price_editable: true, sort_order: 2 }]]);
});
