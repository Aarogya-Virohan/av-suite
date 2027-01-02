import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

let query = '';
vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => '/billing',
  useSearchParams: () => new URLSearchParams(query),
}));
vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));
vi.mock('../../components/layout/AppShell', () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock('../../lib/api-client', () => ({ apiClient: { get: vi.fn(), post: vi.fn(), patch: vi.fn() }, apiErrorCode: () => undefined }));

import { toast } from 'sonner';
import { apiClient } from '../../lib/api-client';
import { useAuthStore } from '../../store';
import BillingPage from '../../app/(dashboard)/billing/page';

const invoice = {
  id: 'i1', invoice_number: 'INV-1', patient_id: 'p1', patient_name: 'Asha Rao', status: 'issued', items: [], line_items: [], subtotal: '10.00',
  discount_amount: '0.00', tax_amount: '0.00', total_amount: '10.00', paid_amount: '0.00', issue_date: '2026-12-01T06:00:00Z',
};
const payment = { id: 'y1', invoice_id: 'i1', patient_id: 'p1', patient_name: 'Asha Rao', amount: '5.00', payment_method: 'cash', payment_date: '2026-12-01T06:00:00Z', status: 'completed', receipt_number: 'RCP-1' };

/** Two clicks in one go, before anything asynchronous can happen, then a third. */
const cases = [
  { name: 'Cancel invoice', tab: 'invoices', open: /^Cancel/, confirm: 'Cancel Invoice', call: () => vi.mocked(apiClient.patch), done: 'Invoice INV-1 cancelled' },
  { name: 'Void payment', tab: 'payments', open: /^Void/, confirm: 'Void Payment', call: () => vi.mocked(apiClient.post), done: 'Payment voided' },
];

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(apiClient.get).mockImplementation(async (url) => {
    const items = url === '/invoices' ? [invoice] : url === '/payments' ? [payment] : [];
    return { data: { items, total: items.length } } as never;
  });
  useAuthStore.setState({
    isAuthenticated: true, role: 'admin',
    capabilities: Object.fromEntries(['invoices.view', 'invoices.edit', 'payments.view', 'payments.delete'].map((k) => [k, 'all'])),
  } as never);
});
afterEach(cleanup);

describe.each(cases)('$name: a double click', ({ tab, open, confirm, call, done }) => {
  const start = async () => {
    query = `tab=${tab}`;
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><BillingPage /></QueryClientProvider>);
    fireEvent.click(await screen.findByRole('button', { name: open }));
    fireEvent.change(screen.getByLabelText('Reason *'), { target: { value: 'Entered twice' } });
    return screen.getByRole('button', { name: confirm }) as HTMLButtonElement;
  };

  it('sends one request and shows one message', async () => {
    let answer!: (v: unknown) => void;
    call().mockImplementation(() => new Promise((r) => { answer = r; }) as never);
    const button = await start();
    // The form is submitted directly too: a disabled button is not the only guard.
    fireEvent.click(button);
    fireEvent.click(button);
    fireEvent.submit(button.form!);
    await waitFor(() => expect(call()).toHaveBeenCalled());
    expect(button.disabled).toBe(true);
    fireEvent.click(button);
    answer({ data: {} });
    await waitFor(() => expect(screen.queryByLabelText('Reason *')).toBeNull());
    expect(call()).toHaveBeenCalledTimes(1);
    expect(vi.mocked(toast.success).mock.calls).toEqual([[done]]);
    expect(toast.error).not.toHaveBeenCalled();
  });

  it('after a failed answer the text is still there and it can be sent again', async () => {
    call().mockRejectedValueOnce(new Error('No connection')).mockResolvedValueOnce({ data: {} } as never);
    const button = await start();
    fireEvent.click(button);
    fireEvent.click(button);
    await waitFor(() => expect(vi.mocked(toast.error).mock.calls).toEqual([['No connection']]));
    await waitFor(() => expect(button.disabled).toBe(false));
    expect((screen.getByLabelText('Reason *') as HTMLTextAreaElement).value).toBe('Entered twice');
    fireEvent.click(button);
    await waitFor(() => expect(vi.mocked(toast.success).mock.calls).toEqual([[done]]));
    expect(call()).toHaveBeenCalledTimes(2);
  });

  it('a reason that is too short locks nothing', async () => {
    const button = await start();
    fireEvent.change(screen.getByLabelText('Reason *'), { target: { value: 'x' } });
    fireEvent.click(button);
    expect(screen.getByText('Write a reason of at least 5 characters')).toBeTruthy();
    expect([button.disabled, call().mock.calls.length]).toEqual([false, 0]);
  });
});
