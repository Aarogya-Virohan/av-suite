import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AxiosError, type InternalAxiosRequestConfig } from 'axios';
import { AppShell } from './AppShell';
import { HeaderCalendar } from './HeaderCalendar';
import { invoiceSearchTerm } from './invoice-search';
import NotFound from '../../app/not-found';
import { apiClient } from '../../lib/api-client';
import { useAuthStore } from '../../store';

const push = vi.fn();
vi.mock('../auth/AuthGuard', () => ({ AuthGuard: ({ children }: { children: React.ReactNode }) => <>{children}</> }));
vi.mock('next/navigation', () => ({
  usePathname: () => '/patients',
  useRouter: () => ({ push, replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

const realAdapter = apiClient.defaults.adapter;
let calls: { url: string; params: Record<string, unknown> }[];
let invoiceFails: boolean;

beforeEach(() => {
  calls = [];
  invoiceFails = false;
  push.mockReset();
  window.matchMedia = vi.fn().mockReturnValue({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() });
  apiClient.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
    calls.push({ url: config.url ?? '', params: (config.params ?? {}) as Record<string, unknown> });
    if (config.url === '/invoices' && invoiceFails) throw new AxiosError('Network Error', 'ERR_NETWORK', config);
    const data =
      config.url === '/invoices'
        ? { items: [{ id: 'i1', invoice_number: 'INV-2627-000004', patient_name: 'Asha Rao' }], total: 1 }
        : { data: [], meta: {} };
    return { data, status: 200, statusText: '', headers: {}, config };
  };
});
afterEach(() => {
  cleanup();
  apiClient.defaults.adapter = realAdapter;
});

function show(capabilities: string[]) {
  useAuthStore.setState({
    isAuthenticated: true,
    role: 'therapist',
    capabilities: Object.fromEntries(capabilities.map((c) => [c, 'all'])),
  } as never);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <AppShell>page</AppShell>
    </QueryClientProvider>,
  );
}
const today = () => new Intl.DateTimeFormat('en-IN', { weekday: 'short', day: 'numeric', month: 'short' }).format(new Date());
const openSearch = (text: string) => {
  fireEvent.keyDown(window, { key: 'k', ctrlKey: true });
  fireEvent.change(screen.getByRole('dialog', { name: 'Search' }).querySelector('input') as HTMLInputElement, { target: { value: text } });
};
const invoiceCalls = () => calls.filter((c) => c.url === '/invoices');

describe('header date', () => {
  it('is plain text without Appointments and opens the calendar with it', () => {
    show(['patients.view']);
    const plain = screen.getByText(today());
    expect(plain.closest('button')).toBeNull();
    expect(plain.className).not.toMatch(/border|bg-card/);
    cleanup();
    show(['patients.view', 'appointments.view']);
    fireEvent.click(screen.getByText(today()));
    expect(screen.getByRole('dialog', { name: /Pick a day/ })).toBeTruthy();
  });

  it('a picked day opens Appointments on exactly that day', () => {
    render(<HeaderCalendar label="today" />);
    fireEvent.click(screen.getByText('today'));
    fireEvent.click(screen.getByRole('button', { name: '15' }));
    const now = new Date();
    expect(push).toHaveBeenCalledWith(`/appointments?date=${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-15`);
  });
});

describe('header search', () => {
  it('uses plain words, and does not offer patients to people who cannot see them', () => {
    show(['patients.view']);
    expect(screen.getByRole('button', { name: 'Search patients or open a page' })).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/command/i);
    cleanup();
    show([]);
    expect(screen.getByRole('button', { name: 'Open a page' })).toBeTruthy();
  });

  it('finds an invoice number with one request and opens it in Billing', async () => {
    show(['patients.view', 'invoices.view']);
    openSearch('INV-2627-0000');
    openSearchAgain('INV-2627-000004');
    fireEvent.click(await screen.findByText('INV-2627-000004'));
    expect(invoiceCalls()).toHaveLength(1);
    expect(invoiceCalls()[0].params.search).toBe('INV-2627-000004');
    expect(push).toHaveBeenCalledWith('/billing?tab=invoices&inv_q=INV-2627-000004');
  });

  it('asks nothing for a name, or without the right to see invoices', async () => {
    show(['patients.view', 'invoices.view']);
    openSearch('Asha');
    await new Promise((r) => setTimeout(r, 500));
    cleanup();
    show(['patients.view']);
    openSearch('INV-2627-000004');
    await new Promise((r) => setTimeout(r, 500));
    expect(invoiceCalls()).toHaveLength(0);
    expect(screen.queryByText('Invoices')).toBeNull();
  });

  it('a failed answer is not shown as "none"', async () => {
    invoiceFails = true;
    show(['patients.view', 'invoices.view']);
    openSearch('INV-2627-000004');
    await waitFor(() => expect(screen.getByText(/Could not load invoices/)).toBeTruthy());
    invoiceFails = false;
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('INV-2627-000004')).toBeTruthy();
  });

  function openSearchAgain(text: string) {
    fireEvent.change(screen.getByRole('dialog', { name: 'Search' }).querySelector('input') as HTMLInputElement, { target: { value: text } });
  }
});

describe('invoiceSearchTerm', () => {
  it.each([
    ['INV-2627-000004', 'INV-2627-000004'],
    [' inv 2627 000004 ', 'INV-2627-000004'],
    ['inv2627000004', 'INV-2627-000004'],
    ['2627-000004', '2627-000004'],
    ['INV-12', 'INV-12'],
    ['inv', null],
    ['Invika Rao', null],
    ['9812 345678', null],
    ['+91 98123 45678', null],
    ['ADP-000004', null],
    ['2026-12', null],
    ['', null],
  ])('%s -> %s', (text, expected) => expect(invoiceSearchTerm(text)).toBe(expected));
});

describe('page for a wrong address', () => {
  it('has a way home and asks the server for nothing', () => {
    render(<NotFound />);
    expect(screen.getByRole('heading', { name: 'Page not found' })).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Go to home page' }).getAttribute('href')).toBe('/home');
    expect(document.body.textContent).not.toMatch(/404/);
    expect(calls).toHaveLength(0);
  });
});
