import React from 'react';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { apiClient } from '../../../lib/api-client';
import { useAuthStore } from '../../../store';
import SettingsPage from './page';

// Next follows window.history: a changed address reaches useSearchParams.
const router = vi.hoisted(() => ({ replace: vi.fn(), listeners: new Set<() => void>() }));
vi.mock('../../../components/layout/AppShell', () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <>{children}</> }));
vi.mock('next/navigation', async () => {
  const { useSyncExternalStore } = await import('react');
  return {
    useRouter: () => router,
    usePathname: () => '/settings',
    useSearchParams: () =>
      new URLSearchParams(
        useSyncExternalStore(
          (run) => (router.listeners.add(run), () => router.listeners.delete(run)),
          () => window.location.search,
        ),
      ),
  };
});
vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));
vi.mock('../../../lib/api-client', () => ({
  apiClient: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), delete: vi.fn() },
  apiErrorCode: () => undefined,
}));

const original = window.history.replaceState;
const go = (url: string) => act(() => window.history.replaceState(null, '', url));
const search = () => window.location.search;
const tab = (name: string) => screen.getByRole('button', { name });
const auditOpen = () => screen.queryByRole('combobox', { name: 'Who' }) !== null;
const open = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <SettingsPage />
    </QueryClientProvider>,
  );

beforeEach(() => {
  window.history.replaceState = function (...args) {
    original.apply(this, args);
    router.listeners.forEach((run) => run());
  };
  window.history.replaceState(null, '', '/settings');
  router.replace.mockReset();
  useAuthStore.setState({ role: 'admin', userId: 'me', capabilities: null as never, fetchMe: vi.fn() as never });
  vi.mocked(apiClient.get).mockImplementation(async (url: string) =>
    ({ data: url === '/settings/clinic' ? { id: 'c1', name: 'Demo', code: 'ADP', city: 'Pune', updated_at: 'v1' } : { data: [], meta: { total: 0 } } }) as never,
  );
});
afterEach(() => {
  cleanup();
  window.history.replaceState = original;
});

describe('Settings: the audit log in the address', () => {
  it('writes the tab, survives a reload with its filters, and takes them away when left', async () => {
    open();
    fireEvent.click(tab('Audit Log'));
    expect(search()).toBe('?tab=audit');
    expect(auditOpen()).toBe(true);
    go('/settings?tab=audit&audit_what=billing&audit_page=2');
    cleanup();
    open(); // reload
    expect((screen.getByRole('combobox', { name: 'What' }) as HTMLSelectElement).value).toBe('billing');
    fireEvent.click(tab('User Management'));
    expect(search()).toBe('');
    expect(auditOpen()).toBe(false);
    // No request to the server for a tab: a failed one would reload the page.
    expect(router.replace).not.toHaveBeenCalled();
  });

  it('keeps what was typed in Clinic & Branding over a visit to the audit log', async () => {
    open();
    const city = () => document.getElementById('clinic-city') as HTMLInputElement;
    await waitFor(() => expect(city()?.value).toBe('Pune'));
    fireEvent.change(city(), { target: { value: 'Typed here' } });
    fireEvent.click(tab('Audit Log'));
    fireEvent.click(tab('Clinic & Branding'));
    expect(city().value).toBe('Typed here');
  });

  it('?tab=account opens My account, also from the audit log', () => {
    go('/settings?tab=account');
    open();
    expect(tab('My account').getAttribute('aria-pressed')).toBe('true');
    expect(auditOpen()).toBe(false);
    expect(document.getElementById('clinic-city')).toBeNull();
    fireEvent.click(tab('Audit Log'));
    expect(search()).toBe('?tab=audit');
    go('/settings?tab=account'); // the sidebar link
    expect(auditOpen()).toBe(false);
  });

  it('gives somebody without audit.view the first tab', async () => {
    useAuthStore.setState({ role: 'therapist', capabilities: { 'settings.view': 'all' } });
    go('/settings?tab=audit&audit_what=billing');
    open();
    await waitFor(() => expect(document.getElementById('clinic-city')).toBeTruthy());
    expect(auditOpen()).toBe(false);
    expect(vi.mocked(apiClient.get).mock.calls.some(([url]) => String(url).startsWith('/audit'))).toBe(false);
  });
});
