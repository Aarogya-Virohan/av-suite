import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { apiClient } from '../../lib/api-client';
import { useAuthStore } from '../../store';
import LoginPage from '../../app/login/page';
import { AuthGuard } from '../../components/auth/AuthGuard';
import { readRememberToken, saveRememberToken } from './two-step';

/** AUTH-b round 2: remember this computer, the Reminder screen, the recovery-code line. */

vi.mock('../../lib/api-client', () => ({
  apiClient: { get: vi.fn(), post: vi.fn(), put: vi.fn() },
  apiErrorCode: (e: { apiErrorCode?: string } | null) => e?.apiErrorCode,
}));
const router = { replace: vi.fn(), push: vi.fn() };
vi.mock('next/navigation', () => ({ useRouter: () => router }));
vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));
vi.mock('qrcode.react', () => ({ QRCodeSVG: () => <svg data-testid="qr" /> }));

const post = vi.mocked(apiClient.post);
const get = vi.mocked(apiClient.get);

function fakeJwt(sub = 'u1') {
  const payload = btoa(JSON.stringify({ sub, clinic_id: 'c1', role: 'front_desk', exp: Math.floor(Date.now() / 1000) + 3600 }));
  return `h.${payload}.s`;
}

function wrap(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

function apiError(detail: unknown, status = 400) {
  const d = detail as { code?: string; message?: string };
  return Object.assign(new Error(d.message ?? 'x'), { apiErrorCode: d.code, response: { status, data: { detail } } });
}

const CHALLENGE = () => apiError({ code: 'TWO_STEP_CODE_REQUIRED', message: 'm', challenge_token: 'chal' });
const LATER = new Date(Date.now() + 30 * 864e5).toISOString();

let status: Record<string, unknown>;

beforeEach(() => {
  status = { on: false, on_since: null, recovery_codes_low: false, available: true, setup_required: false, reminder: false };
  useAuthStore.setState({ mustChangePassword: false, twoStepSetupRequired: false, userId: null, email: null });
  get.mockImplementation(async (url: string) => {
    if (url === '/two-step') return { data: { data: status } };
    if (url === '/auth/me') return { data: { data: { user: { id: 'u1', role: 'front_desk', email: 'desk@clinic.in' } } } };
    return { data: { data: [] } };
  });
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  post.mockReset();
  window.localStorage.clear();
  window.sessionStorage.clear();
  window.history.replaceState(null, '', '/');
});

async function passwordStep(email = 'desk@clinic.in') {
  wrap(<LoginPage />);
  fireEvent.change(await screen.findByLabelText('Email Address'), { target: { value: email } });
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'secret-password' } });
  fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));
}

describe('remember this computer', () => {
  it('is not ticked by default, and an unticked code asks for nothing to be remembered', async () => {
    post.mockRejectedValueOnce(CHALLENGE()).mockResolvedValueOnce({ data: { data: { access_token: fakeJwt() } } });
    await passwordStep();
    const box = (await screen.findByLabelText('Remember this computer for 30 days')) as HTMLInputElement;
    expect(box.checked).toBe(false);
    fireEvent.change(screen.getByLabelText('Code'), { target: { value: '123456' } });
    fireEvent.click(screen.getByRole('button', { name: 'Continue' }));
    await waitFor(() =>
      expect(post).toHaveBeenLastCalledWith('/auth/login/code', { challenge_token: 'chal', code: '123456', remember: false }),
    );
    expect(readRememberToken('desk@clinic.in')).toBeNull();
  });

  it('is not offered with a recovery code', async () => {
    post.mockRejectedValueOnce(CHALLENGE());
    await passwordStep();
    await screen.findByLabelText('Remember this computer for 30 days');
    fireEvent.click(screen.getByRole('button', { name: 'Use a recovery code' }));
    expect(screen.queryByLabelText('Remember this computer for 30 days')).toBeNull();
  });

  it('ticked: keeps the token for this person and sends it with the password next time', async () => {
    post
      .mockRejectedValueOnce(CHALLENGE())
      .mockResolvedValueOnce({ data: { data: { access_token: fakeJwt(), remember_token: 'rem-desk', remember_until: LATER } } });
    await passwordStep('Desk@Clinic.in');
    fireEvent.click(await screen.findByLabelText('Remember this computer for 30 days'));
    fireEvent.change(screen.getByLabelText('Code'), { target: { value: '123456' } });
    fireEvent.click(screen.getByRole('button', { name: 'Continue' }));
    await waitFor(() => expect(readRememberToken('desk@clinic.in')).toBe('rem-desk'));
    expect(post).toHaveBeenLastCalledWith('/auth/login/code', { challenge_token: 'chal', code: '123456', remember: true });
    cleanup();
    // Signed out again (the remembered computer stays).
    window.localStorage.removeItem('token');
    window.localStorage.removeItem('access_token');
    useAuthStore.getState().logout();

    post.mockResolvedValueOnce({ data: { data: { access_token: fakeJwt() } } });
    await passwordStep('desk@clinic.in');
    await waitFor(() =>
      expect(post).toHaveBeenLastCalledWith('/auth/login', {
        email: 'desk@clinic.in', password: 'secret-password', remember_token: 'rem-desk',
      }),
    );
  });

  it('two people on one computer each have their own; another person sends none', async () => {
    saveRememberToken('asha@clinic.in', 'rem-asha', LATER);
    post.mockRejectedValueOnce(CHALLENGE());
    await passwordStep('ravi@clinic.in');
    await screen.findByTestId('login-code-step');
    expect(post.mock.calls[0][1]).toEqual({ email: 'ravi@clinic.in', password: 'secret-password' });
    expect(readRememberToken('asha@clinic.in')).toBe('rem-asha');
  });

  it('a refused token is removed and the code is asked', async () => {
    saveRememberToken('desk@clinic.in', 'rem-old', LATER);
    post.mockRejectedValueOnce(CHALLENGE());
    await passwordStep();
    await screen.findByTestId('login-code-step');
    expect(readRememberToken('desk@clinic.in')).toBeNull();
  });

  it('an expired token is removed and not sent', async () => {
    saveRememberToken('desk@clinic.in', 'rem-expired', new Date(Date.now() - 1000).toISOString());
    expect(readRememberToken('desk@clinic.in')).toBeNull();
    expect(window.localStorage.length).toBe(0);
  });

  it('signing out keeps it', async () => {
    saveRememberToken('desk@clinic.in', 'rem-desk', LATER);
    useAuthStore.getState().logout();
    expect(readRememberToken('desk@clinic.in')).toBe('rem-desk');
  });
});

function guard() {
  window.localStorage.setItem('token', fakeJwt());
  window.localStorage.setItem('access_token', fakeJwt());
  return wrap(
    <AuthGuard>
      <p>dashboard</p>
    </AuthGuard>,
  );
}

describe('Reminder mode', () => {
  it('offers setup once a day; Later always works', async () => {
    status.reminder = true;
    guard();
    expect(await screen.findByTestId('two-step-reminder')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Set up now' })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Later' }));
    expect(await screen.findByText('dashboard')).toBeTruthy();
    cleanup();
    guard();
    expect(await screen.findByText('dashboard')).toBeTruthy();
    expect(screen.queryByTestId('two-step-reminder')).toBeNull();
  });

  it('stays up across a remount inside the CRM until the person chooses', async () => {
    status.reminder = true;
    guard();
    expect(await screen.findByTestId('two-step-reminder')).toBeTruthy();
    cleanup(); // e.g. the dashboard sends the person on to Home
    guard();
    expect(await screen.findByTestId('two-step-reminder')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Later' }));
    cleanup();
    guard();
    expect(await screen.findByText('dashboard')).toBeTruthy();
    expect(screen.queryByTestId('two-step-reminder')).toBeNull();
  });

  it('is per person in this browser', async () => {
    status.reminder = true;
    window.localStorage.setItem('av_two_step_reminder:someone-else', new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' }));
    guard();
    expect(await screen.findByTestId('two-step-reminder')).toBeTruthy();
  });

  it('does not stop someone on the way to another tool', async () => {
    status.reminder = true;
    window.history.replaceState(null, '', '/?next=%2Fposture');
    guard();
    expect(await screen.findByText('dashboard')).toBeTruthy();
    expect(screen.queryByTestId('two-step-reminder')).toBeNull();
  });

  it('is never shown when the server does not ask for it (no key, Required, or already on)', async () => {
    status.reminder = false;
    guard();
    expect(await screen.findByText('dashboard')).toBeTruthy();
    expect(screen.queryByTestId('two-step-reminder')).toBeNull();
  });

  it('Required still shows the setup screen with no Later', async () => {
    status.setup_required = true;
    guard();
    expect(await screen.findByTestId('force-two-step-setup')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Later' })).toBeNull();
  });
});

describe('after a recovery-code sign-in', () => {
  it('shows one line with a link to set up a new phone', async () => {
    window.sessionStorage.setItem('av_two_step_recovery_used', '1');
    guard();
    const note = await screen.findByTestId('recovery-note');
    expect(note.textContent).toContain('You signed in with a recovery code.');
    expect(screen.getByRole('link', { name: 'Set up on a new phone' }).getAttribute('href')).toContain('/settings?tab=account');
    fireEvent.click(screen.getByRole('button', { name: 'Close' }));
    expect(screen.queryByTestId('recovery-note')).toBeNull();
  });

  it('the login page notes a recovery-code sign-in', async () => {
    post.mockRejectedValueOnce(CHALLENGE()).mockResolvedValueOnce({ data: { data: { access_token: fakeJwt() } } });
    await passwordStep();
    await screen.findByTestId('login-code-step');
    fireEvent.click(screen.getByRole('button', { name: 'Use a recovery code' }));
    fireEvent.change(screen.getByLabelText('Recovery code'), { target: { value: 'aaaaa-bbbbb' } });
    fireEvent.click(screen.getByRole('button', { name: 'Continue' }));
    await waitFor(() => expect(window.sessionStorage.getItem('av_two_step_recovery_used')).toBe('1'));
  });
});
