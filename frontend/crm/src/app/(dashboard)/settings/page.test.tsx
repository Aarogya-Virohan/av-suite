import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { apiClient } from '../../../lib/api-client';
import { useAuthStore } from '../../../store';
import SettingsPage from './page';
import TherapistsPage from '../therapists/page';

vi.mock('../../../components/layout/AppShell', () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <>{children}</> }));
vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace: vi.fn() }),
  usePathname: () => '/settings',
  useSearchParams: () => new URLSearchParams(),
}));
vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));
vi.mock('../../../lib/api-client', () => ({
  apiClient: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), delete: vi.fn() },
  apiErrorCode: (e: any) => e?.apiErrorCode,
}));

const get = vi.mocked(apiClient.get);
const patch = vi.mocked(apiClient.patch);
const stored = {
  id: 'c1', name: 'Demo', code: 'ADP', branding_logo_url: null, branding_color: null, logo_bg_mode: 'as_is',
  plan_tier: 'free', city: 'Pune', state: 'MH', updated_at: 'v1', created_at: '',
};

function open(page = <SettingsPage />) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}>{page}</QueryClientProvider>);
  return client;
}
const field = (id: string) => document.getElementById(id) as HTMLInputElement;
const type = (id: string, value: string) => fireEvent.change(field(id), { target: { value } });
const save = () => fireEvent.click(screen.getByRole('button', { name: 'Save Settings' }));

beforeEach(() => {
  useAuthStore.setState({ role: 'admin', userId: 'me', capabilities: null as never, fetchMe: vi.fn() as never });
  get.mockImplementation(async (url: string) => ({ data: url === '/settings/clinic' ? stored : { data: [] } }) as never);
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe('Settings > Clinic & Branding in two tabs (BT-B7)', () => {
  it('sends only the changed field, then goes on with the new value', async () => {
    let server = { ...stored };
    get.mockImplementation(async (url: string) => ({ data: url === '/settings/clinic' ? server : { data: [] } }) as never);
    patch.mockImplementation(async (_url, body: any) => {
      server = { ...server, ...body, updated_at: `${server.updated_at}+` };
      return { data: server } as never;
    });
    open();
    await waitFor(() => expect(field('clinic-city')?.value).toBe('Pune'));
    type('clinic-city', 'Goa');
    save();
    await waitFor(() => expect(patch).toHaveBeenCalledWith('/settings/clinic', { city: 'Goa', expected_updated_at: 'v1' }));
    await waitFor(() => expect(screen.getByRole('button', { name: 'Save Settings' })).toHaveProperty('disabled', false));
    type('clinic-state', 'GA');
    save();
    await waitFor(() => expect(patch).toHaveBeenLastCalledWith('/settings/clinic', { state: 'GA', expected_updated_at: 'v1+' }));
    save();
    await waitFor(() => expect(screen.queryByRole('alert')).toBeNull());
  });

  it('keeps the typed text when someone else saved first, and Reload shows the new version', async () => {
    patch.mockRejectedValue(Object.assign(new Error('Someone else changed this in the meantime. Reload to see the new version.'), { apiErrorCode: 'CHANGED_ELSEWHERE' }));
    open();
    await waitFor(() => expect(field('clinic-city')?.value).toBe('Pune'));
    type('clinic-city', 'Typed here');
    save();
    expect((await screen.findByRole('alert')).textContent).toContain('Someone else changed this');
    expect(field('clinic-city').value).toBe('Typed here');
    get.mockImplementation(async () => ({ data: { ...stored, city: 'Delhi', updated_at: 'v2' } }) as never);
    fireEvent.click(screen.getByRole('button', { name: 'Reload' }));
    await waitFor(() => expect(field('clinic-city').value).toBe('Delhi'));
    expect(screen.queryByRole('alert')).toBeNull();
  });
});

describe('load errors (BT-B9)', () => {
  it('a failed load never shows an empty form or list', async () => {
    get.mockRejectedValue(new Error('x'));
    open();
    expect((await screen.findByRole('alert')).textContent).toBe('Could not load the clinic settings.');
    expect(screen.queryByRole('button', { name: 'Save Settings' })).toBeNull();
    for (const [tab, what] of [['User Management', 'the users'], ['Audit Log', 'the audit log']]) {
      fireEvent.click(screen.getByRole('button', { name: tab }));
      expect((await screen.findByRole('alert')).textContent).toBe(`Could not load ${what}.`);
      expect(screen.queryByText(/No records found|No key actions/)).toBeNull();
    }
  });

  it('Therapists: error first, the list after Try again', async () => {
    get.mockRejectedValue(new Error('x'));
    open(<TherapistsPage />);
    expect((await screen.findByRole('alert')).textContent).toBe('Could not load the therapists.');
    get.mockResolvedValue({ data: { data: [{ id: 't', role: 'therapist', first_name: 'Asha', last_name: 'Rao', email: 'a@x.in', is_active: true }] } } as never);
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('Asha Rao')).toBeTruthy();
    expect(screen.queryByRole('alert')).toBeNull();
  });
});
