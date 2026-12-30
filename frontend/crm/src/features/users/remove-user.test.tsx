import React from 'react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AxiosError } from 'axios';

vi.mock('../../components/layout/AppShell', () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <>{children}</> }));
vi.mock('next/navigation', () => ({ useRouter: () => ({ replace: vi.fn() }), usePathname: () => '/settings', useSearchParams: () => new URLSearchParams() }));
vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));

import { toast } from 'sonner';
import { apiClient, NETWORK_MESSAGE } from '../../lib/api-client';
import { useAuthStore } from '../../store';
import SettingsPage from '../../app/(dashboard)/settings/page';

// The real api client with a made-up server behind it, so the message takes its real way to the screen.
const user = { id: 'u2', first_name: 'Ravi', last_name: 'Shah', email: 'r@x.in', role: 'admin', is_active: true, tools: {} };
let refusal: { status: number; data: unknown } | null;

beforeEach(() => {
  vi.spyOn(console, 'warn').mockImplementation(() => {});
  vi.spyOn(window, 'confirm').mockReturnValue(true);
  apiClient.defaults.adapter = async (config) => {
    const ok = (data: unknown) => ({ data, status: 200, statusText: '', headers: {}, config });
    if (config.url === '/settings/clinic') return ok({ id: 'c1', name: 'Demo', code: 'ADP', updated_at: 'v1' });
    if (config.method !== 'delete') return ok({ data: config.url === '/users' ? [user] : [] });
    if (!refusal) throw new AxiosError('Network Error', 'ERR_NETWORK', config);
    throw new AxiosError('Request failed', 'ERR', config, null, { ...ok(refusal.data), status: refusal.status });
  };
  useAuthStore.setState({ isAuthenticated: true, role: 'admin', userId: 'me', capabilities: { 'users.view': 'all', 'users.delete': 'all' } } as never);
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

const OWNER = 'Only the clinic owner can change this account.';
it.each([
  ['an object (the owner)', { status: 403, data: { detail: { code: 'OWNER_PROTECTED', message: OWNER } } }, OWNER],
  ['a sentence', { status: 400, data: { detail: 'Cannot remove the last clinic administrator.' } }, 'Cannot remove the last clinic administrator.'],
  ['a list', { status: 422, data: { detail: [{ msg: 'Value error, Not possible' }] } }, 'Not possible'],
  ['no answer at all', null, NETWORK_MESSAGE],
])('removing a user is refused with %s: the screen shows plain text', async (_name, answer, shown) => {
  refusal = answer;
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><SettingsPage /></QueryClientProvider>);
  fireEvent.click(await screen.findByText('User Management'));
  fireEvent.click(await screen.findByRole('button', { name: 'Remove Ravi Shah' }));
  await waitFor(() => expect(toast.error).toHaveBeenCalledWith(shown));
  expect(toast.success).not.toHaveBeenCalled();
});
