import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { AxiosError, AxiosHeaders, type AxiosResponse, type InternalAxiosRequestConfig } from 'axios';
import { apiClient } from '../../lib/api-client';
import { useAuthStore } from '../../store';
import LoginPage from '../../app/login/page';
import ForgotPasswordPage from '../../app/forgot-password/page';
import ResetPasswordPage from '../../app/reset-password/page';
import { tokenFromHash } from './password-reset';

const replace = vi.fn();
const router = { replace, push: vi.fn() };
vi.mock('next/navigation', () => ({ useRouter: () => router }));

type Answer = { status: number; data?: unknown } | 'network';
const originalAdapter = apiClient.defaults.adapter;
let calls: { url: string; body: unknown }[] = [];

function server(answers: Record<string, Answer>) {
  apiClient.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
    const url = config.url ?? '';
    calls.push({ url, body: config.data ? JSON.parse(config.data) : null });
    const answer = answers[url] ?? { status: 404, data: { detail: 'Not Found' } };
    if (answer === 'network') throw new AxiosError('Network Error', 'ERR_NETWORK', config);
    const response: AxiosResponse = { status: answer.status, data: answer.data, statusText: '', headers: new AxiosHeaders(), config };
    if (answer.status >= 400) throw new AxiosError(`Request failed with status code ${answer.status}`, 'ERR', config, null, response);
    return response;
  };
}

const AVAILABLE = '/auth/password-reset/available';
const REQUEST = '/auth/password-reset/request';
const CONFIRM = '/auth/password-reset/confirm';

beforeEach(() => {
  calls = [];
  window.localStorage.clear();
  window.history.replaceState(null, '', '/login');
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  apiClient.defaults.adapter = originalAdapter;
});

describe('login page', () => {
  it('shows "Forgot password?" only when the server offers it', async () => {
    server({ [AVAILABLE]: { status: 200, data: { data: { available: true } } } });
    render(<LoginPage />);
    const link = await screen.findByRole('link', { name: 'Forgot password?' });
    expect(link.getAttribute('href')).toBe('/forgot-password');
  });

  it.each<[string, Answer]>([
    ['mail off', { status: 200, data: { data: { available: false } } }],
    ['an older server', { status: 404, data: { detail: 'Not Found' } }],
    ['a server error', { status: 500, data: 'x' }],
    ['no connection', 'network'],
    ['an odd answer', { status: 200, data: { data: { available: 'yes' } } }],
  ])('stays as it is with %s', async (_name, answer) => {
    server({ [AVAILABLE]: answer });
    render(<LoginPage />);
    await waitFor(() => expect(calls.map((c) => c.url)).toEqual([AVAILABLE]));
    await new Promise((r) => setTimeout(r, 10));
    expect(screen.queryByText('Forgot password?')).toBeNull();
    expect(screen.getByRole('button', { name: 'Sign in' })).toBeTruthy();
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('says that the password was changed after a reset', async () => {
    window.history.replaceState(null, '', '/login?reset=1');
    server({});
    render(<LoginPage />);
    expect((await screen.findByRole('status')).textContent).toBe(
      'Your password has been changed. Please sign in with the new password.',
    );
  });
});

describe('forgot-password page', () => {
  const submit = (email: string) => {
    fireEvent.change(screen.getByLabelText('Email Address'), { target: { value: email } });
    fireEvent.click(screen.getByRole('button', { name: 'Send link' }));
  };

  it('sends the email and shows the answer of the server', async () => {
    server({ [REQUEST]: { status: 200, data: { data: { message: 'If this email has an account...' } } } });
    render(<ForgotPasswordPage />);
    submit('  asha@clinic.in ');
    expect((await screen.findByRole('status')).textContent).toBe('If this email has an account...');
    expect(calls).toEqual([{ url: REQUEST, body: { email: 'asha@clinic.in' } }]);
  });

  it('asks for a valid email first', () => {
    server({});
    render(<ForgotPasswordPage />);
    submit('asha');
    expect(screen.getByRole('alert').textContent).toBe('Please enter a valid email address');
    expect(calls).toEqual([]);
  });

  it('shows the message when mail is off or the limit is reached', async () => {
    server({ [REQUEST]: { status: 503, data: { detail: { code: 'MAIL_OFF', message: 'Not available right now.' } } } });
    render(<ForgotPasswordPage />);
    submit('asha@clinic.in');
    expect((await screen.findByRole('alert')).textContent).toBe('Not available right now.');
  });
});

describe('reset-password page', () => {
  const open = (hash = '#token=abc_DEF-123') => {
    window.history.replaceState(null, '', `/reset-password${hash}`);
    return render(<ResetPasswordPage />);
  };
  const fill = (next: string, repeat = next) => {
    fireEvent.change(screen.getByLabelText('New password'), { target: { value: next } });
    fireEvent.change(screen.getByLabelText('Repeat new password'), { target: { value: repeat } });
  };
  const save = () => screen.getByRole('button', { name: 'Save new password' }) as HTMLButtonElement;

  it('reads the token after the #', () => {
    expect(tokenFromHash('#token=abc_DEF-123')).toBe('abc_DEF-123');
    expect(tokenFromHash('#token=')).toBeNull();
    expect(tokenFromHash('')).toBeNull();
  });

  it('takes the token out of the address bar and calls nothing when it opens', async () => {
    server({});
    const { container } = open();
    await screen.findByLabelText('New password');
    expect(window.location.href).not.toContain('token');
    expect(window.location.hash).toBe('');
    expect(container.innerHTML).not.toContain('abc_DEF-123');
    expect(calls).toEqual([]);
  });

  it('saves, signs this browser out and goes to login', async () => {
    window.localStorage.setItem('token', 'old-session');
    window.localStorage.setItem('userEmail', 'someone@clinic.in');
    useAuthStore.setState({ isAuthenticated: true, token: 'old-session' });
    server({ [CONFIRM]: { status: 200, data: { data: { message: 'ok' } } } });
    open();
    await screen.findByLabelText('New password');
    fill('short');
    expect(save().disabled).toBe(true);
    fill('New-Sunrise-43', 'New-Sunrise-44');
    expect(save().disabled).toBe(true);
    expect(screen.getByText('The two passwords do not match.')).toBeTruthy();
    fill('New-Sunrise-43');
    fireEvent.click(save());
    await waitFor(() => expect(replace).toHaveBeenCalledWith('/login?reset=1'));
    expect(calls).toEqual([{ url: CONFIRM, body: { token: 'abc_DEF-123', new_password: 'New-Sunrise-43' } }]);
    expect(window.localStorage.getItem('token')).toBeNull();
    expect(window.localStorage.getItem('userEmail')).toBeNull();
    expect(useAuthStore.getState().isAuthenticated).toBe(false);
  });

  it('keeps the form for a refused password and tries again with the same link', async () => {
    server({ [CONFIRM]: { status: 422, data: { detail: { code: 'PASSWORD_POLICY', message: 'The password cannot be your email address.' } } } });
    open();
    await screen.findByLabelText('New password');
    fill('asha@clinic.in');
    fireEvent.click(save());
    expect((await screen.findByRole('alert')).textContent).toBe('The password cannot be your email address.');
    fireEvent.click(save());
    await waitFor(() => expect(calls.length).toBe(2));
    expect((calls[1].body as { token: string }).token).toBe('abc_DEF-123');
    expect(replace).not.toHaveBeenCalled();
  });

  it('offers a new link when this one no longer works, and keeps the session', async () => {
    window.localStorage.setItem('token', 'old-session');
    server({ [CONFIRM]: { status: 400, data: { detail: { code: 'RESET_LINK_INVALID', message: 'This link no longer works. Please ask for a new one.' } } } });
    open();
    await screen.findByLabelText('New password');
    fill('New-Sunrise-43');
    fireEvent.click(save());
    expect((await screen.findByRole('status')).textContent).toBe('This link no longer works. Please ask for a new one.');
    expect(screen.getByRole('link', { name: 'Send a new link' }).getAttribute('href')).toBe('/forgot-password');
    expect(window.localStorage.getItem('token')).toBe('old-session');
  });

  it('explains what to do without a token', async () => {
    server({});
    open('');
    expect(await screen.findByRole('link', { name: 'Send a new link' })).toBeTruthy();
  });

  it('an old session in this browser does not take the person away from the page', async () => {
    window.localStorage.setItem('token', 'old-session');
    server({ '/auth/me': { status: 401, data: { detail: 'Not signed in' } } });
    open();
    await screen.findByLabelText('New password');
    const before = window.location.href;
    await apiClient.get('/auth/me').catch(() => {});
    expect(window.location.href).toBe(before);
    expect(window.localStorage.getItem('token')).toBeNull();
    expect(screen.getByLabelText('New password')).toBeTruthy();
  });
});
