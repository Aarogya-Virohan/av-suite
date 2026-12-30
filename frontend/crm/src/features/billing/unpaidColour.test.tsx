import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => '/billing',
  useSearchParams: () => new URLSearchParams(''),
}));
vi.mock('../../components/layout/AppShell', () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock('../../lib/api-client', () => ({ apiClient: { get: vi.fn(), post: vi.fn(), patch: vi.fn() }, apiErrorCode: () => undefined }));

import { apiClient } from '../../lib/api-client';
import { useAuthStore } from '../../store';
import BillingPage from '../../app/(dashboard)/billing/page';
import { PatientBillingTab } from '../patients/components/PatientBillingTab';
import { InvoicePreviewModal } from './components/InvoicePreviewModal';

const STATES = ['issued', 'unpaid', 'overdue', 'partial', 'paid', 'draft', 'cancelled'];
const COLOURS = ['text-info', 'text-info', 'text-danger', 'text-warn', 'text-ok', 'text-slate-600', 'text-slate-600'];
const invoices = STATES.map((status, n) => ({
  id: `i${n}`, invoice_number: `INV-${n}`, patient_id: 'p1', patient_name: 'Asha Rao', status, items: [], line_items: [], subtotal: '10.00',
  discount_amount: '0.00', tax_amount: '0.00', total_amount: '10.00', paid_amount: '0.00', issue_date: `2026-12-0${9 - n}T06:00:00Z`,
}));

const show = (ui: React.ReactElement) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);
const colours = () =>
  screen
    .getAllByText(/^(Unpaid|Overdue|Partly paid|Paid|Draft|Cancelled)$/)
    .filter((el) => el.className.includes('rounded-full'))
    .map((el) => el.className.match(/text-(info|danger|warn|ok|slate-600)\b/)?.[0]);

beforeEach(() => {
  vi.mocked(apiClient.get).mockImplementation(async (url) => ({ data: url === '/invoices' ? { items: invoices, total: invoices.length } : { items: [], total: 0 } }) as never);
  useAuthStore.setState({ isAuthenticated: true, role: 'admin', capabilities: { 'invoices.view': 'all' } } as never);
});
afterEach(cleanup);

describe('"Unpaid" is blue whether the invoice is new or its payment was voided; overdue stays red', () => {
  it('billing page', async () => {
    show(<BillingPage />);
    await screen.findByText('INV-0');
    expect(colours()).toEqual(COLOURS);
  });
  it('patient Billing tab', async () => {
    show(<PatientBillingTab patientId="p1" />);
    await screen.findByText('INV-0');
    expect(colours()).toEqual(COLOURS);
  });
  it('invoice window', () => {
    const seen = invoices.map((invoice) => {
      const view = show(<InvoicePreviewModal isOpen onClose={() => {}} invoice={invoice as never} />);
      const [colour] = colours();
      view.unmount();
      return colour;
    });
    expect(seen).toEqual(COLOURS);
  });
});
