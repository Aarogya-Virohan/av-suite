import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, renderHook, screen, waitFor, act } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { apiClient } from '../../lib/api-client';
import { useAuthStore } from '../../store';
import LoginPage from '../../app/login/page';
import { ForceTwoStepSetup } from '../../components/auth/ForceTwoStepSetup';
import { rememberDestination, takeDestination } from '../../lib/after-password-change';
import { useChangePassword } from './api';

/**
 * AUTH-b review fix: "two-step setup required" is a forced step like a
 * temporary password. The person stays in the CRM, the tool from ?next= is
 * kept, and it opens only after the last forced step is done.
 */

vi.mock('../../lib/hub', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../lib/hub')>()),
  HUB_MODE: true,
}));
vi.mock('../../lib/api-client', () => ({
  apiClient: { get: vi.fn(), post: vi.fn(), put: vi.fn() },
  apiErrorCode: (e: { apiErrorCode?: string } | null) => e?.apiErrorCode,
}));
const routerReplace = vi.fn();
// Stable like the real router (a new object per render would re-run the login page's mount effect).
const router = { replace: routerReplace, push: vi.fn() };
vi.mock('next/navigation', () => ({ useRouter: () => router }));
vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));
vi.mock('qrcode.react', () => ({ QRCodeSVG: () => <svg data-testid="qr" /> }));

const post = vi.mocked(apiClient.post);
const get = vi.mocked(apiClient.get);
const TOOL = '/posture/sessions/abc';
const realLocation = window.location;
let replace: ReturnType<typeof vi.fn>;

function fakeJwt() {
  const payload = btoa(JSON.stringify({ sub: 'u1', clinic_id: 'c1', role: 'front_desk', exp: Math.floor(Date.now() / 1000) + 3600 }));
  return `h.${payload}.s`;
}

function wrap(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

function toolCalls() {
  return replace.mock.calls.map((c) => String(c[0])).filter((u) => u.startsWith('/posture'));
}

beforeEach(() => {
  replace = vi.fn();
  // jsdom cannot navigate: a stand-in location with ?next=<tool>.
  Object.defineProperty(window, 'location', {
    configurable: true,
    writable: true,
    value: { ...realLocation, search: `?next=${encodeURIComponent(TOOL)}`, pathname: '/crm/login', replace, assign: vi.fn() },
  });
  useAuthStore.setState({ mustChangePassword: false, twoStepSetupRequired: false });
  get.mockImplementation(async (url: string) => {
    if (url === '/two-step') return { data: { data: { setup_required: false } } };
    return { data: { data: [] } };
  });
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  window.localStorage.clear();
  window.sessionStorage.clear();
  Object.defineProperty(window, 'location', { configurable: true, writable: true, value: realLocation });
});

async function signIn() {
  wrap(<LoginPage />);
  fireEvent.change(await screen.findByLabelText('Email Address'), { target: { value: 'desk@clinic.in' } });
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'secret-password' } });
  fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));
}

describe('two-step setup is a forced step', () => {
  it('case 1: login with setup required stays in the CRM and keeps the tool', async () => {
    post.mockResolvedValueOnce({
      data: { data: { access_token: fakeJwt(), must_change_password: false, two_step_setup_required: true } },
    });
    await signIn();
    await waitFor(() => expect(routerReplace).toHaveBeenCalled());
    expect(toolCalls()).toEqual([]);
    expect(useAuthStore.getState().twoStepSetupRequired).toBe(true);
    expect(takeDestination()).toBe(TOOL);
  });

  it('control: without setup required the tool opens straight away', async () => {
    post.mockResolvedValueOnce({ data: { data: { access_token: fakeJwt(), must_change_password: false } } });
    await signIn();
    await waitFor(() => expect(toolCalls()).toEqual([TOOL]));
  });

  it('case 1: the tool opens after Done on the recovery codes', async () => {
    rememberDestination(TOOL);
    useAuthStore.setState({ twoStepSetupRequired: true });
    post.mockImplementation(async (url: string) => {
      if (url === '/two-step/setup') return { data: { data: { key: 'ABCDEFGHIJKLMNOP', qr_text: 'otpauth://totp/x', account: 'a' } } };
      return { data: { data: { access_token: fakeJwt(), recovery_codes: ['AAAAA-BBBBB'] } } };
    });
    wrap(<ForceTwoStepSetup />);
    fireEvent.change(screen.getByLabelText('Your password'), { target: { value: 'pw' } });
    fireEvent.click(screen.getByRole('button', { name: 'Continue' }));
    fireEvent.change(await screen.findByLabelText('Code from the app'), { target: { value: '123456' } });
    fireEvent.click(screen.getByRole('button', { name: 'Turn on' }));
    await screen.findByTestId('recovery-codes');
    expect(toolCalls()).toEqual([]);
    fireEvent.click(screen.getByLabelText('I have saved these codes'));
    fireEvent.click(screen.getByRole('button', { name: 'Done' }));
    expect(toolCalls()).toEqual([TOOL]);
    expect(useAuthStore.getState().twoStepSetupRequired).toBe(false);
  });

  it('case 2: temporary password and setup: password first, then setup, then the tool', async () => {
    post.mockResolvedValueOnce({
      data: { data: { access_token: fakeJwt(), must_change_password: true, two_step_setup_required: true } },
    });
    await signIn();
    await waitFor(() => expect(routerReplace).toHaveBeenCalled());
    expect(toolCalls()).toEqual([]);

    // The password change answer says setup is still due: the tool must not open yet.
    post.mockResolvedValueOnce({ data: { data: { access_token: fakeJwt(), must_change_password: false, two_step_setup_required: true } } });
    const qc = new QueryClient();
    const { result } = renderHook(() => useChangePassword(), {
      wrapper: ({ children }) => <QueryClientProvider client={qc}>{children}</QueryClientProvider>,
    });
    await act(async () => {
      await result.current.mutateAsync({ current_password: 'old-password', new_password: 'new-password-123' } as never);
    });
    expect(toolCalls()).toEqual([]);
    expect(useAuthStore.getState().mustChangePassword).toBe(false);
    expect(useAuthStore.getState().twoStepSetupRequired).toBe(true);
    expect(takeDestination()).toBe(TOOL); // still kept for after the setup
  });

  it('case 2 control: a temporary password alone still opens the tool after the change', async () => {
    rememberDestination(TOOL);
    useAuthStore.setState({ mustChangePassword: true, twoStepSetupRequired: false });
    post.mockResolvedValueOnce({ data: { data: { access_token: fakeJwt(), must_change_password: false, two_step_setup_required: false } } });
    const qc = new QueryClient();
    const { result } = renderHook(() => useChangePassword(), {
      wrapper: ({ children }) => <QueryClientProvider client={qc}>{children}</QueryClientProvider>,
    });
    await act(async () => {
      await result.current.mutateAsync({ current_password: 'old-password', new_password: 'new-password-123' } as never);
    });
    expect(toolCalls()).toEqual([TOOL]);
  });

  it('case 4: already signed in, /login?next=<tool>, setup required: stays in the CRM', async () => {
    window.localStorage.setItem('token', fakeJwt());
    window.localStorage.setItem('access_token', fakeJwt());
    get.mockImplementation(async (url: string) => {
      if (url === '/two-step') return { data: { data: { setup_required: true } } };
      return { data: { data: [] } };
    });
    wrap(<LoginPage />);
    await waitFor(() => expect(routerReplace).toHaveBeenCalled());
    expect(toolCalls()).toEqual([]);
    expect(useAuthStore.getState().twoStepSetupRequired).toBe(true);
    expect(takeDestination()).toBe(TOOL);
  });

  it('case 4 control: already signed in without setup due goes to the tool', async () => {
    window.localStorage.setItem('token', fakeJwt());
    window.localStorage.setItem('access_token', fakeJwt());
    wrap(<LoginPage />);
    await waitFor(() => expect(toolCalls()).toEqual([TOOL]));
  });
});
