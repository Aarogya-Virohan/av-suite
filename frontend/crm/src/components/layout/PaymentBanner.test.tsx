import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider, focusManager } from '@tanstack/react-query';
import { AxiosError, type InternalAxiosRequestConfig } from 'axios';
import { toast } from 'sonner';
import { AppShell } from './AppShell';
import { HomeShell } from '../home/HomeShell';
import { apiClient } from '../../lib/api-client';
import { useAuthStore } from '../../store';
import type { UserRole } from '../../types/api';

// The guard has its own tests; the shells and the api client here are the real ones.
vi.mock('../auth/AuthGuard', () => ({ AuthGuard: ({ children }: { children: React.ReactNode }) => <>{children}</> }));
vi.mock('next/navigation', () => ({
  usePathname: () => '/patients',
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

const MARKET = 'https://market.example.com';
const DAY = 24 * 60 * 60 * 1000;
const LINK_FAILED = 'We could not open the payment page just now. Please try again in a moment.';

type Answer = { status: number; body?: unknown } | 'network';
const ok = (data: unknown): Answer => ({ status: 200, body: { data, meta: {} } });
const fail = (status: number, code: string, message = 'Server text'): Answer => ({
  status,
  body: { data: null, meta: { error: { code, message, details: null } } },
});
const row = (over: Record<string, unknown> = {}) => ({
  id: 's1',
  plan_name: 'Posture Analysis (monthly)',
  tools: [{ id: 'posture-tool', name: 'Posture Analysis' }],
  status: 'payment_due',
  paid_until: null,
  payment_action: 'update_payment',
  ...over,
});
const list = (...rows: unknown[]) => ok({ subscriptions: rows });

let mine: () => Answer | Promise<Answer>;
let link: () => Answer | Promise<Answer>;
let calls: string[];
const count = (part: string) => calls.filter((u) => u.includes(part)).length;
const assign = vi.fn();
const realAdapter = apiClient.defaults.adapter;

async function adapter(config: InternalAxiosRequestConfig) {
  const url = config.url ?? '';
  calls.push(url);
  const answer = url.endsWith('/payment-link') ? await link() : url === '/subscriptions/mine' ? await mine() : ok([]);
  if (answer === 'network') throw new AxiosError('Network Error', 'ERR_NETWORK', config);
  const response = { data: answer.body, status: answer.status, statusText: '', headers: {}, config };
  if (answer.status >= 400) {
    throw new AxiosError(`Request failed with status code ${answer.status}`, 'ERR', config, null, response);
  }
  return response;
}

function open(Shell: typeof AppShell = AppShell) {
  // The same defaults as AppProviders.
  const client = new QueryClient({
    defaultOptions: { queries: { staleTime: 5 * 60 * 1000, retry: 1, refetchOnWindowFocus: false } },
  });
  const page = (key: string) => (
    <QueryClientProvider client={client}>
      <Shell key={key}>
        <p>Page {key}</p>
      </Shell>
    </QueryClientProvider>
  );
  const view = render(page('one'));
  return { ...view, client, goTo: (key: string) => view.rerender(page(key)) };
}
const settle = () => act(async () => void (await new Promise((r) => setTimeout(r, 30))));
const banner = () => screen.queryByTestId('payment-banner');
const button = () => screen.findByRole('button', { name: 'Update payment method' });

beforeEach(() => {
  calls = [];
  mine = () => list(row());
  link = () => ok({ url: 'https://rzp.io/i/example' });
  apiClient.defaults.adapter = adapter;
  assign.mockReset();
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  vi.stubGlobal('location', { ...window.location, pathname: '/patients', search: '', assign });
  vi.stubEnv('NEXT_PUBLIC_MARKETPLACE_URL', `${MARKET}/`);
  vi.spyOn(console, 'warn').mockImplementation(() => {});
  useAuthStore.setState({ role: 'admin', clinicId: 'c1', isAuthenticated: true, capabilities: {} });
});
afterEach(() => {
  cleanup();
  focusManager.setFocused(undefined);
  apiClient.defaults.adapter = realAdapter;
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.restoreAllMocks();
});

describe('payment banner: when it is off', () => {
  it.each(['', 'not an address', 'http://market.example.com'])('address "%s": no request, page unchanged', async (value) => {
    vi.stubEnv('NEXT_PUBLIC_MARKETPLACE_URL', value);
    for (const Shell of [AppShell, HomeShell]) {
      const { container, unmount } = open(Shell);
      await settle();
      expect(container.querySelector('main')?.innerHTML).toBe('<p>Page one</p>');
      unmount();
    }
    expect(count('/subscriptions')).toBe(0);
  });

  it.each(['therapist', 'front_desk'] as UserRole[])('%s: no request, no banner', async (role) => {
    useAuthStore.setState({ role });
    open();
    await settle();
    expect(count('/subscriptions')).toBe(0);
    expect(banner()).toBeNull();
  });

  it.each<[string, Answer]>([
    ['503', fail(503, 'PAYMENTS_NOT_AVAILABLE')],
    ['403', fail(403, 'FORBIDDEN')],
    ['500', { status: 500, body: 'x' }],
    ['network error', 'network'],
  ])('%s: no banner, no toast, and one request over two page changes', async (_name, answer) => {
    const toastError = vi.spyOn(toast, 'error');
    mine = () => answer;
    const { goTo, container } = open();
    await settle();
    goTo('two');
    await settle();
    goTo('three');
    await settle();
    expect(screen.getByText('Page three')).toBeTruthy();
    expect(container.querySelector('main')?.children).toHaveLength(1);
    expect(count('/subscriptions/mine')).toBe(1);
    expect(toastError).not.toHaveBeenCalled();
  });
});

describe('payment banner: rows', () => {
  it.each([AppShell, HomeShell])('is the first thing in main and is not printed', async (Shell) => {
    const { container } = open(Shell);
    await button();
    const first = container.querySelector('main')?.firstElementChild;
    expect(first).toBe(banner());
    expect(first?.classList.contains('no-print')).toBe(true);
    expect(first?.getAttribute('role')).toBe('status');
    expect(count('/payment-link')).toBe(0);
  });

  it('shows the page while the list is still loading', () => {
    mine = () => new Promise<Answer>(() => {});
    open();
    expect(screen.getByText('Page one')).toBeTruthy();
    expect(banner()).toBeNull();
  });

  it('adds the date in India time when paid_until is in the future', async () => {
    // 20:00 UTC is already the next day in India.
    mine = () => list(row({ paid_until: '2099-12-24T20:00:00+00:00' }));
    open();
    expect(
      await screen.findByText(
        'The last automatic payment for Posture Analysis did not go through. Your tools stay open until at least 25 Dec 2099.',
      ),
    ).toBeTruthy();
  });

  it.each([new Date(Date.now() - DAY).toISOString(), null])('paid_until %s: no date', async (paid_until) => {
    mine = () => list(row({ paid_until }));
    open();
    expect(await screen.findByText('The last automatic payment for Posture Analysis did not go through.')).toBeTruthy();
  });

  it('buy again: links to My account in a new tab, no date', async () => {
    mine = () => list(row({ payment_action: 'buy_again', paid_until: new Date(Date.now() + DAY).toISOString() }));
    open();
    const a = await screen.findByRole('link', { name: 'Open My account' });
    expect(a.getAttribute('href')).toBe(`${MARKET}/account`);
    expect(a.getAttribute('target')).toBe('_blank');
    expect(a.getAttribute('rel')).toBe('noopener noreferrer');
    expect(
      screen.getByText(
        'The automatic payment for Posture Analysis has stopped. You can buy again or cancel in My account on the marketplace.',
      ),
    ).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Update payment method' })).toBeNull();
  });

  it('two subscriptions: one row each; tool names in plain English, plan name without tools', async () => {
    mine = () =>
      list(
        row({ tools: [{ id: 'a', name: 'CRM' }, { id: 'b', name: 'Exercise Library' }, { id: 'c', name: 'Posture Analysis' }] }),
        row({ id: 's2', payment_action: 'buy_again', tools: [], plan_name: 'Clinic plan' }),
        row({ id: 's3', payment_action: null }),
        row({ id: 's4', payment_action: 'something_new' }),
      );
    open();
    expect(await screen.findByText(/for CRM, Exercise Library and Posture Analysis did not/)).toBeTruthy();
    expect(screen.getByText(/for Clinic plan has stopped/)).toBeTruthy();
    expect(banner()?.children).toHaveLength(2);
  });

  it('only unknown or no actions: no element', async () => {
    mine = () => list(row({ payment_action: 'something_new' }), row({ id: 's2', payment_action: null }));
    open();
    await settle();
    expect(count('/subscriptions/mine')).toBe(1);
    expect(banner()).toBeNull();
  });

  it('asks again when the person comes back to the tab; a failed answer keeps the rows', async () => {
    open();
    await button();
    mine = () => ({ status: 500 });
    act(() => focusManager.setFocused(false));
    act(() => focusManager.setFocused(true));
    await settle();
    expect(count('/subscriptions/mine')).toBe(2);
    expect(banner()).not.toBeNull();
    mine = () => list();
    act(() => focusManager.setFocused(false));
    act(() => focusManager.setFocused(true));
    await waitFor(() => expect(banner()).toBeNull());
  });
});

describe('payment banner: the button', () => {
  it('opens the link in the same tab, asks once on a double click, and keeps the link nowhere', async () => {
    const { client } = open();
    const b = await button();
    fireEvent.click(b);
    fireEvent.click(b);
    expect(b.getAttribute('aria-disabled')).toBe('true');
    await waitFor(() => expect(assign).toHaveBeenCalledWith('https://rzp.io/i/example'));
    fireEvent.click(b);
    await settle();
    expect(calls.filter((u) => u === '/subscriptions/s1/payment-link')).toHaveLength(1);
    expect(assign).toHaveBeenCalledTimes(1);
    const kept = [client.getQueryCache().getAll(), client.getMutationCache().getAll()].flat().map((e) => e.state);
    expect(JSON.stringify(kept)).not.toContain('rzp.io');
  });

  it('409: shows the message, loads the list again, and the message stays when the row is gone', async () => {
    link = () => fail(409, 'PAYMENT_UPDATE_NOT_NEEDED', 'Your payment is up to date. There is nothing to change.');
    open();
    const b = await button();
    mine = () => list();
    fireEvent.click(b);
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Update payment method' })).toBeNull());
    expect(screen.getByText('Your payment is up to date. There is nothing to change.')).toBeTruthy();
    expect(count('/subscriptions/mine')).toBe(2);
    expect(assign).not.toHaveBeenCalled();
  });

  it.each<[string, Answer]>([
    ['502', fail(502, 'PAYMENT_PROVIDER_UNAVAILABLE')],
    ['network error', 'network'],
    ['http address', ok({ url: 'http://rzp.io/i/example' })],
    ['script address', ok({ url: 'javascript:alert(1)' })],
    ['no address', ok({})],
  ])('%s: calm message, then it can be tried again', async (_name, answer) => {
    link = () => answer;
    open();
    fireEvent.click(await button());
    expect(await screen.findByText(LINK_FAILED)).toBeTruthy();
    expect(assign).not.toHaveBeenCalled();
    link = () => ok({ url: 'https://rzp.io/i/example' });
    fireEvent.click(await button());
    await waitFor(() => expect(assign).toHaveBeenCalledTimes(1));
    expect(screen.queryByText(LINK_FAILED)).toBeNull();
  });

  it('after the back button it works again and the list is loaded again', async () => {
    open();
    const b = await button();
    fireEvent.click(b);
    await waitFor(() => expect(assign).toHaveBeenCalledTimes(1));
    const back = (persisted: boolean) =>
      act(async () => void window.dispatchEvent(Object.assign(new Event('pageshow'), { persisted })));
    await back(false);
    expect(count('/subscriptions/mine')).toBe(1);
    await back(true);
    await settle();
    expect(count('/subscriptions/mine')).toBe(2);
    expect(b.getAttribute('aria-disabled')).toBe('false');
    fireEvent.click(b);
    await waitFor(() => expect(assign).toHaveBeenCalledTimes(2));
  });

  it('does not take the person away from another page when the link comes late', async () => {
    let answer: (a: Answer) => void = () => {};
    link = () => new Promise<Answer>((r) => (answer = r));
    const { goTo } = open();
    fireEvent.click(await button());
    await settle();
    goTo('two');
    answer(ok({ url: 'https://rzp.io/i/example' }));
    await settle();
    expect(assign).not.toHaveBeenCalled();
  });
});
