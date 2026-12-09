import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { apiClient } from '../../lib/api-client';
import { useAuthStore } from '../../store';
import { ChangePasswordForm } from './ChangePasswordForm';
import { tokenFromAnswer } from './api';
import { ForcePasswordChange } from '../../components/auth/ForcePasswordChange';
import { AuthGuard } from '../../components/auth/AuthGuard';
import { rememberDestination } from '../../lib/after-password-change';

vi.mock('../../lib/api-client', () => ({ apiClient: { get: vi.fn(), post: vi.fn() }, apiErrorCode: vi.fn() }));
vi.mock('next/navigation', () => ({ useRouter: () => ({ replace: vi.fn(), push: vi.fn() }) }));
const toastSuccess = vi.fn();
vi.mock('sonner', () => ({ toast: { success: (...a: unknown[]) => toastSuccess(...a), error: vi.fn(), info: vi.fn() } }));

const post = vi.mocked(apiClient.post);
const get = vi.mocked(apiClient.get);

function wrap(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

function fill(current: string, next: string, confirm = next) {
  fireEvent.change(screen.getByLabelText(/temporary password|current password/i), { target: { value: current } });
  fireEvent.change(screen.getByLabelText('New password'), { target: { value: next } });
  fireEvent.change(screen.getByLabelText('Repeat new password'), { target: { value: confirm } });
}

/** A JWT-shaped token that parseJwt can read and that has not expired. */
function fakeJwt() {
  const payload = btoa(JSON.stringify({ sub: 'u1', clinic_id: 'c1', role: 'admin', exp: Math.floor(Date.now() / 1000) + 3600 }));
  return `h.${payload}.s`;
}

beforeEach(() => {
  useAuthStore.setState({ email: 'asha@clinic.in', mustChangePassword: false });
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  window.localStorage.clear();
});

describe('tokenFromAnswer', () => {
  it('reads the token at the top level or inside data', () => {
    expect(tokenFromAnswer({ access_token: 'a' })).toBe('a');
    expect(tokenFromAnswer({ data: { access_token: 'b' } })).toBe('b');
    expect(tokenFromAnswer({ data: {} })).toBeNull();
    expect(tokenFromAnswer(undefined)).toBeNull();
  });
});

describe('ChangePasswordForm', () => {
  it('keeps the button off until the policy and the repeat match', () => {
    wrap(<ChangePasswordForm />);
    const button = screen.getByRole('button', { name: 'Change password' }) as HTMLButtonElement;
    fill('old-password-1', 'short');
    expect(button.disabled).toBe(true);
    fill('old-password-1', 'asha@clinic.in');
    expect(button.disabled).toBe(true);
    fill('old-password-1', 'old-password-1');
    expect(button.disabled).toBe(true);
    fill('old-password-1', 'a-brand-new-one', 'a-brand-new-two');
    expect(button.disabled).toBe(true);
    expect(screen.getByText('The two passwords do not match.')).toBeTruthy();
    fill('old-password-1', 'a-brand-new-one');
    expect(button.disabled).toBe(false);
  });

  it('sends current + new, stores the new token, clears the forced flag and the fields', async () => {
    useAuthStore.setState({ mustChangePassword: true });
    const token = fakeJwt();
    post.mockResolvedValue({ data: { access_token: token } } as never);
    get.mockResolvedValue({ data: { data: { user: { id: 'u1', email: 'asha@clinic.in', must_change_password: false }, capabilities: {} } } } as never);
    const onDone = vi.fn();
    wrap(<ChangePasswordForm forced onDone={onDone} />);
    fill('Temp-Pass-1234', 'a-brand-new-one');
    fireEvent.click(screen.getByRole('button', { name: 'Set my password' }));
    await waitFor(() => expect(onDone).toHaveBeenCalled());
    expect(post).toHaveBeenCalledWith('/auth/change-password', { current_password: 'Temp-Pass-1234', new_password: 'a-brand-new-one' });
    expect(window.localStorage.getItem('token')).toBe(token);
    expect(useAuthStore.getState().mustChangePassword).toBe(false);
    expect((screen.getByLabelText('New password') as HTMLInputElement).value).toBe('');
    // The password is never put in a toast.
    expect(JSON.stringify(toastSuccess.mock.calls)).not.toContain('a-brand-new-one');
  });

  it("shows the server's message and keeps the form on a refusal", async () => {
    post.mockRejectedValue(Object.assign(new Error('Current password is incorrect'), { response: { status: 400 } }));
    wrap(<ChangePasswordForm />);
    fill('wrong-one-123', 'a-brand-new-one');
    fireEvent.click(screen.getByRole('button', { name: 'Change password' }));
    const alert = await screen.findByTestId('change-password-error');
    expect(alert.textContent).toBe('Current password is incorrect');
    expect((screen.getByLabelText('New password') as HTMLInputElement).value).toBe('a-brand-new-one');
  });
});

describe('forced change (AuthGuard)', () => {
  it('shows only the change-password screen, not the page, while the flag is on', async () => {
    window.localStorage.setItem('token', fakeJwt());
    get.mockResolvedValue({ data: { data: { user: { id: 'u1', email: 'asha@clinic.in', role: 'admin', must_change_password: true }, capabilities: {} } } } as never);
    wrap(
      <AuthGuard>
        <p>PATIENT LIST</p>
      </AuthGuard>,
    );
    expect(await screen.findByTestId('force-password-change')).toBeTruthy();
    expect(screen.queryByText('PATIENT LIST')).toBeNull();
    expect(screen.getByRole('button', { name: 'Set my password' })).toBeTruthy();
    expect(screen.getByRole('button', { name: /Sign out/ })).toBeTruthy();
  });

  it('opens the page once the flag is off', async () => {
    window.localStorage.setItem('token', fakeJwt());
    get.mockResolvedValue({ data: { data: { user: { id: 'u1', email: 'asha@clinic.in', role: 'admin', must_change_password: false }, capabilities: {} } } } as never);
    wrap(
      <AuthGuard>
        <p>PATIENT LIST</p>
      </AuthGuard>,
    );
    expect(await screen.findByText('PATIENT LIST')).toBeTruthy();
    expect(screen.queryByTestId('force-password-change')).toBeNull();
  });

  it('after the forced change, goes on to the tool link the person came for (Issue 5)', async () => {
    const replace = vi.fn();
    const realLocation = window.location;
    Object.defineProperty(window, 'location', { configurable: true, value: { ...realLocation, replace } });
    try {
      const dest = '/posture/analyze?patient_id=7&return=/crm/patients/7';
      rememberDestination(dest);
      window.localStorage.setItem('token', fakeJwt());
      get.mockResolvedValue({ data: { data: { user: { id: 'u1', email: 'asha@clinic.in', role: 'therapist', must_change_password: true }, capabilities: {} } } } as never);
      post.mockResolvedValue({ data: { access_token: fakeJwt() } } as never);
      // The real structure: the guard drops the form the moment the flag turns off.
      wrap(
        <AuthGuard>
          <p>PATIENT LIST</p>
        </AuthGuard>,
      );
      await screen.findByTestId('force-password-change');
      fill('Temp-Pass-1234', 'a-brand-new-one');
      fireEvent.click(screen.getByRole('button', { name: 'Set my password' }));
      await waitFor(() => expect(replace).toHaveBeenCalledWith(dest));
    } finally {
      Object.defineProperty(window, 'location', { configurable: true, value: realLocation });
    }
  });

  it('the screen renders on its own too', () => {
    wrap(<ForcePasswordChange />);
    expect(screen.getByText('Choose your own password')).toBeTruthy();
  });
});
