import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => '/billing',
  useSearchParams: () => new URLSearchParams(''),
}));
vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));
vi.mock('../../components/layout/AppShell', () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock('../../lib/api-client', () => ({
  apiClient: { get: vi.fn(), post: vi.fn(), patch: vi.fn() },
  apiErrorCode: (e: { apiErrorCode?: string } | null) => e?.apiErrorCode,
}));

import { toast } from 'sonner';
import { apiClient } from '../../lib/api-client';
import { useAuthStore } from '../../store';
import { clinicToday } from '../../lib/datetime';
import { invoiceFormSchema, paymentFormSchema } from '../../lib/schemas';
import BillingPage from '../../app/(dashboard)/billing/page';
import { PatientBillingTab } from '../patients/components/PatientBillingTab';
import { CreateInvoiceSlideOver } from './components/CreateInvoiceSlideOver';
import { InvoicePreviewModal } from './components/InvoicePreviewModal';
import { PackageSlideOver } from './components/PackageSlideOver';
import { RecordPaymentSlideOver } from './components/RecordPaymentSlideOver';
import { usePackages } from './api';
import { discountProblem } from './discountReason';
import { formatDayTime, hasReceipt, invoiceStatusLabel, invoiceStatusQuery } from './labels';

const api = apiClient as unknown as Record<'get' | 'post' | 'patch', ReturnType<typeof vi.fn>>;
const ALL = Object.fromEntries(
  ['invoices.view', 'invoices.create', 'invoices.edit', 'invoices.discount_override', 'payments.view', 'payments.record', 'payments.delete',
    'packages.view', 'packages.create', 'packages.edit', 'patients.view'].map((k) => [k, 'all']),
);
const inv = (n: number, extra = {}) => ({
  id: `i${n}`, invoice_number: `INV-${n}`, patient_id: `p${n}`, patient_name: n === 2 ? 'Asha Rao' : 'Harsh Rao', status: 'issued', items: [], line_items: [],
  subtotal: '1000.00', discount_amount: '0.00', tax_amount: '0.00', total_amount: '1000.00', paid_amount: '0.00', issue_date: '2026-12-01T06:00:00Z', ...extra,
});
const pack = { id: 'k1', clinic_id: 'c', name: 'Back care', total_sessions: 10, price: '5000.00', validity_days: 60, status: 'active', created_at: 'a', updated_at: '2026-12-01T00:00:00.123456Z' };
let rows: Record<string, unknown[] | Error>;

function show(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

beforeEach(() => {
  rows = { '/invoices': [], '/payments': [], '/packages': [], '/settings/fee-items': [] };
  api.get.mockReset().mockImplementation(async (path: string) => {
    const r = rows[path] ?? [];
    if (r instanceof Error) throw r;
    return { data: path === '/settings/fee-items' ? r : { items: r, total: r.length } };
  });
  api.post.mockReset();
  api.patch.mockReset();
  useAuthStore.setState({ isAuthenticated: true, role: 'admin', capabilities: ALL } as never);
});
afterEach(cleanup);

describe('words and small rules', () => {
  it('one word per state, and Unpaid asks for both stored values', () => {
    expect(['issued', 'unpaid', 'partial', 'paid', 'cancelled'].map(invoiceStatusLabel)).toEqual(['Unpaid', 'Unpaid', 'Partly paid', 'Paid', 'Cancelled']);
    expect(invoiceStatusQuery('unpaid')).toEqual({ status: 'unpaid', also_status: 'issued' });
    expect(invoiceStatusQuery('issued')).toEqual({ status: 'unpaid', also_status: 'issued' });
    expect(invoiceStatusQuery('paid')).toEqual({ status: 'paid' });
  });
  it('India time, whatever the device', () => expect(formatDayTime('2026-12-30T12:30:00Z')).toBe('30 Dec 2026, 06:00 PM'));
  it('a free invoice is paid but has no receipt', () => {
    expect(hasReceipt({ status: 'paid', paid_amount: '0.00' })).toBe(false);
    expect(hasReceipt({ status: 'partial', paid_amount: '10.00' })).toBe(true);
  });
  it('discount problems', () => {
    const pct = (percent: string) => discountProblem({ mode: 'percent', percent, amount: 0, subtotal: 100 });
    expect([pct(''), pct('0'), pct('100')]).toEqual([null, null, null]);
    expect(pct('110')).toMatch(/between 0% and 100%/);
    expect(pct('-5')).toMatch(/between/);
    const amt = (amount: number, subtotal: number) => discountProblem({ mode: 'amount', percent: '', amount, subtotal });
    expect(amt(100, 100)).toBeNull();
    expect(amt(100.01, 100)).toMatch(/more than the subtotal/);
    expect(amt(50, 0)).toBeNull();
  });
  it('payment and line limits', () => {
    const pay = (amount: number) => paymentFormSchema.safeParse({ invoice_id: 'i', patient_id: 'p', amount, payment_method: 'cash', payment_date: '2026-12-01' }).success;
    expect([0.5, 0.01, 100.1, 0.07, 1234567.89, 99999999.99].map(pay)).toEqual(Array(6).fill(true));
    expect([0, 100.005, 0.001, 100000000].map(pay)).toEqual(Array(4).fill(false));
    const line = (item: object) => invoiceFormSchema.shape.items.safeParse([{ description: 'x', quantity: 1, unit_price: 1, total_price: 1, ...item }]).success;
    expect(line({})).toBe(true);
    expect([{ description: '   ' }, { description: 'x'.repeat(256) }, { quantity: 1.5 }, { unit_price: 100000000 }].map(line)).toEqual(Array(4).fill(false));
  });
});

describe('a failed load is an error, not an empty list (BT-B9)', () => {
  it('Invoices tab: message, no 0, and Try again', async () => {
    rows['/invoices'] = new Error('x');
    show(<BillingPage />);
    expect(await screen.findByText('Could not load invoices.')).toBeTruthy();
    expect(screen.queryByText('No records found.')).toBeNull();
    expect(screen.getByRole('button', { name: /^Invoices/ }).textContent).toContain('–');
    rows['/invoices'] = [inv(1)];
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('INV-1')).toBeTruthy();
    expect(screen.queryByText('Could not load invoices.')).toBeNull();
  });
  it('patient Billing tab shows no 0.00', async () => {
    rows['/invoices'] = new Error('x');
    show(<PatientBillingTab patientId="p1" />);
    expect(await screen.findByText('Could not load invoices.')).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/0\.00|No invoices/);
  });
  it('an empty answer still shows the empty text', async () => {
    show(<PatientBillingTab patientId="p1" />);
    expect(await screen.findByText('No invoices for this patient yet.')).toBeTruthy();
  });
  it('Record Payment does not say there is nothing to pay', async () => {
    rows['/invoices'] = new Error('x');
    show(<RecordPaymentSlideOver isOpen onClose={() => {}} />);
    expect(await screen.findByText('Could not load invoices.')).toBeTruthy();
    expect(screen.queryByText('No invoices with a balance due')).toBeNull();
  });
});

describe('Record Payment', () => {
  const open = async () => {
    rows['/invoices'] = [inv(1), inv(2), inv(3, { status: 'cancelled' }), inv(4, { status: 'draft' })];
    show(<RecordPaymentSlideOver isOpen onClose={() => {}} />);
    await screen.findByRole('option', { name: /INV-1/ });
    return screen.getByLabelText('Invoice *') as HTMLSelectElement;
  };
  it('offers no cancelled or draft invoice, and the search narrows the list', async () => {
    const select = await open();
    expect(within(select).queryByText(/INV-3|INV-4/)).toBeNull();
    fireEvent.change(screen.getByLabelText('Search the invoice list'), { target: { value: 'asha' } });
    expect(within(select).getAllByRole('option').map((o) => o.textContent)).toEqual(['Select invoice… (1 found)', expect.stringContaining('INV-2')]);
    fireEvent.change(select, { target: { value: 'i2' } });
    fireEvent.change(screen.getByLabelText('Search the invoice list'), { target: { value: 'zzz' } });
    expect(select.value).toBe('i2');
  });
  it('a second try sends exactly the same payment', async () => {
    const select = await open();
    fireEvent.change(select, { target: { value: 'i1' } });
    api.post.mockRejectedValueOnce(new Error('lost')).mockResolvedValueOnce({ data: {} });
    fireEvent.click(screen.getByRole('button', { name: 'Record Payment' }));
    await waitFor(() => expect(api.post).toHaveBeenCalledTimes(1));
    await new Promise((r) => setTimeout(r, 30));
    fireEvent.click(screen.getByRole('button', { name: 'Record Payment' }));
    await waitFor(() => expect(api.post).toHaveBeenCalledTimes(2));
    expect(api.post.mock.calls[1]).toEqual(api.post.mock.calls[0]);
    expect(clinicToday(new Date(api.post.mock.calls[0][1].payment_date))).toBe(clinicToday());
  });
  it('a future date is stopped at the field', async () => {
    const select = await open();
    fireEvent.change(select, { target: { value: 'i1' } });
    fireEvent.change(screen.getByLabelText('Payment Date *'), { target: { value: '2099-01-01' } });
    fireEvent.click(screen.getByRole('button', { name: 'Record Payment' }));
    expect(await screen.findByText('The payment date cannot be in the future')).toBeTruthy();
    expect(api.post).not.toHaveBeenCalled();
  });
});

describe('Create Invoice discount', () => {
  const type = (value: string) => {
    fireEvent.click(screen.getByRole('button', { name: '%' }));
    fireEvent.change(document.getElementById('inv-discount-pct') as HTMLInputElement, { target: { value } });
  };
  it('110% is told at once', () => {
    show(<CreateInvoiceSlideOver isOpen onClose={() => {}} />);
    type('110');
    expect(screen.getByText('The discount must be between 0% and 100%')).toBeTruthy();
    type('25');
    expect(screen.getByLabelText(/Reason for discount above 20%/)).toBeTruthy();
  });
  it('without the permission the message comes while typing, not a reason box', () => {
    useAuthStore.setState({ role: 'front_desk', capabilities: { ...ALL, 'invoices.discount_override': 'none' } } as never);
    show(<CreateInvoiceSlideOver isOpen onClose={() => {}} />);
    type('20');
    expect(screen.queryByText(/needs an extra permission/)).toBeNull();
    type('25');
    expect(screen.getByText('A discount above 20% needs an extra permission. Ask your admin.')).toBeTruthy();
    expect(screen.queryByLabelText(/Reason for discount/)).toBeNull();
  });
  it('says when the fee list could not be loaded', async () => {
    rows['/settings/fee-items'] = new Error('x');
    show(<CreateInvoiceSlideOver isOpen onClose={() => {}} />);
    expect(await screen.findByText(/Could not load the fee list/)).toBeTruthy();
  });
});

describe('packages (LIVE-C2)', () => {
  const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
  it('adds one, and checks the fields first', async () => {
    api.post.mockResolvedValue({ data: pack });
    const onClose = vi.fn();
    show(<PackageSlideOver item={null} isOpen onClose={onClose} />);
    fireEvent.click(screen.getByRole('button', { name: 'Add Package' }));
    expect(screen.getByText('Enter a name for the package')).toBeTruthy();
    type('Name *', ' Neck care ');
    type('Sessions *', '1.5');
    type('Price (₹) *', '4999.5');
    type('Valid for (days) *', '30');
    fireEvent.click(screen.getByRole('button', { name: 'Add Package' }));
    expect(screen.getByText('Enter a whole number, e.g. 10')).toBeTruthy();
    type('Sessions *', '5');
    fireEvent.click(screen.getByRole('button', { name: 'Add Package' }));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(api.post).toHaveBeenCalledWith('/packages', { name: 'Neck care', total_sessions: 5, price: '4999.50', validity_days: 30 });
  });
  it('a reload that fails keeps the typed text and says so, although the old list is still there', async () => {
    rows['/packages'] = [pack];
    const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
    // The Packages list behind the drawer has loaded: its rows are what a failed refetch hands back.
    const List = () => <>{usePackages().data?.length ?? 0} packages</>;
    render(
      <QueryClientProvider client={client}>
        <List />
        <PackageSlideOver item={pack as never} isOpen onClose={vi.fn()} />
      </QueryClientProvider>,
    );
    await screen.findByText(/1 packages/);
    type('Price (₹) *', '5500');
    const message = 'Someone else changed this in the meantime. Reload to see the new version.';
    api.patch.mockRejectedValueOnce(Object.assign(new Error(message), { apiErrorCode: 'CHANGED_ELSEWHERE' }));
    fireEvent.click(screen.getByRole('button', { name: 'Save Changes' }));
    await screen.findByText(message);
    vi.mocked(toast.error).mockClear();
    rows['/packages'] = new Error('no connection');
    fireEvent.click(screen.getByRole('button', { name: 'Reload' }));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('Could not load the package. Please try again.'));
    expect((screen.getByLabelText('Price (₹) *') as HTMLInputElement).value).toBe('5500');
    expect(screen.getByText(message)).toBeTruthy();
  });
  it('sends only what changed, and keeps the text when someone else was faster', async () => {
    const onClose = vi.fn();
    show(<PackageSlideOver item={pack as never} isOpen onClose={onClose} />);
    type('Price (₹) *', '5500');
    api.patch.mockRejectedValueOnce(Object.assign(new Error('Someone else changed this in the meantime. Reload to see the new version.'), { apiErrorCode: 'CHANGED_ELSEWHERE' }));
    fireEvent.click(screen.getByRole('button', { name: 'Save Changes' }));
    expect(await screen.findByText(/Someone else changed this/)).toBeTruthy();
    expect(api.patch).toHaveBeenCalledWith('/packages/k1', { price: '5500.00', expected_updated_at: pack.updated_at });
    expect((screen.getByLabelText('Price (₹) *') as HTMLInputElement).value).toBe('5500');
    rows['/packages'] = [{ ...pack, name: 'New name', updated_at: 'later' }];
    fireEvent.click(screen.getByRole('button', { name: 'Reload' }));
    await waitFor(() => expect((screen.getByLabelText('Name *') as HTMLInputElement).value).toBe('New name'));
    api.patch.mockResolvedValueOnce({ data: pack });
    type('Price (₹) *', '5500');
    fireEvent.click(screen.getByRole('button', { name: 'Save Changes' }));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(api.patch).toHaveBeenLastCalledWith('/packages/k1', { price: '5500.00', expected_updated_at: 'later' });
  });
  it('the buttons follow the permissions', async () => {
    rows['/packages'] = [pack];
    useAuthStore.setState({ role: 'front_desk', capabilities: { 'packages.view': 'all' } } as never);
    show(<BillingPage />);
    expect(await screen.findByText('Back care')).toBeTruthy();
    expect(screen.queryByRole('button', { name: /Add Package|Edit Back care/ })).toBeNull();
  });
});

describe('preview of a cancelled invoice', () => {
  it('says cancelled and asks for nothing', () => {
    show(<InvoicePreviewModal isOpen onClose={() => {}} invoice={inv(1, { status: 'cancelled', paid_amount: '400.00' }) as never} />);
    expect(screen.getByText('CANCELLED')).toBeTruthy();
    expect(screen.queryByText('Balance due')).toBeNull();
    expect(document.body.innerHTML).not.toContain('made by the server');
  });
});
