import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { CreateInvoiceSlideOver } from './components/CreateInvoiceSlideOver';
import { apiClient } from '../../lib/api-client';
import { invoiceFormSchema } from '../../lib/schemas';
import { useAuthStore } from '../../store';

vi.mock('next/navigation', () => ({ useRouter: () => ({ replace: vi.fn(), push: vi.fn() }), usePathname: () => '/billing' }));
vi.mock('../../lib/api-client', () => ({ apiClient: { get: vi.fn(async () => ({ data: { data: [], items: [] } })), post: vi.fn() } }));

beforeEach(() => vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-10T20:00:00Z') })); // 11 Dec, 01:30 in India
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const MESSAGE = 'The issue date cannot be in the future';

describe('issue date of a new invoice', () => {
  it('takes today in India and earlier days, not later ones', () => {
    const ok = (day: string) => invoiceFormSchema.shape.issue_date.safeParse(day).success;
    expect([ok('2026-12-11'), ok('2025-01-31'), ok('2026-12-12'), ok('2027-01-01'), ok('')]).toEqual([true, true, false, false, false]);
  });

  it('says it at the field and sends nothing; the due date may be later', async () => {
    useAuthStore.setState({ isAuthenticated: true, capabilities: { 'invoices.create': 'all', 'patients.view': 'all' } });
    render(
      <QueryClientProvider client={new QueryClient()}>
        <CreateInvoiceSlideOver isOpen onClose={() => {}} />
      </QueryClientProvider>,
    );
    const issue = screen.getByLabelText('Issue Date *') as HTMLInputElement;
    expect([issue.value, issue.max]).toEqual(['2026-12-11', '2026-12-11']);
    expect((screen.getByLabelText('Due Date') as HTMLInputElement).max).toBe('');
    fireEvent.change(issue, { target: { value: '2026-12-12' } });
    fireEvent.change(screen.getByLabelText('Due Date'), { target: { value: '2027-02-01' } });
    fireEvent.click(screen.getByRole('button', { name: /Generate Invoice/ }));
    const message = await screen.findByText(MESSAGE);
    expect(message.parentElement).toBe(issue.parentElement);
    expect(apiClient.post).not.toHaveBeenCalled();
    fireEvent.change(issue, { target: { value: '2026-12-11' } });
    await vi.waitFor(() => expect(screen.queryByText(MESSAGE)).toBeNull());
  });
});
