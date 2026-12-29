// @vitest-environment jsdom
import React, { useState } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AxiosError, AxiosHeaders, type AxiosResponse } from 'axios';
import { apiClient } from '../../lib/api-client';
import { canReauthenticate } from '../../lib/api-client-reauth';
import { useAuthStore } from '../../store';
import LoginPage from '../../app/login/page';
import { AuthGuard } from './AuthGuard';

vi.mock('next/navigation', () => ({ useRouter: () => ({ replace: vi.fn(), push: vi.fn() }) }));

const token = (n: number, sub = 'u1') =>
  `h.${btoa(JSON.stringify({ sub, clinic_id: 'c1', role: 'admin', n, exp: Math.floor(Date.now() / 1000) + 3600 }))}.s`;
const original = apiClient.defaults.adapter;
let valid: string;
let twoStepRequired: boolean;
let saved: string[];

beforeEach(() => {
  valid = token(1);
  twoStepRequired = false;
  saved = [];
  localStorage.setItem('token', valid);
  apiClient.defaults.adapter = async (config) => {
    const answer = (status: number, data: unknown) => {
      const response = { status, data, statusText: '', headers: new AxiosHeaders(), config } as AxiosResponse;
      if (status >= 400) throw new AxiosError(`Request failed with status code ${status}`, 'E', config, null, response);
      return response;
    };
    if (config.url === '/auth/login') {
      if (JSON.parse(config.data).password !== 'right') return answer(401, { detail: 'Incorrect email or password.' });
      valid = token(2);
      return answer(200, { data: { access_token: valid } });
    }
    if (config.headers.Authorization !== `Bearer ${valid}`) return answer(401, { detail: 'Session ended. Please sign in again.' });
    if (config.url === '/auth/me') {
      return answer(200, { data: { user: { id: 'u1', clinic_id: 'c1', role: 'admin', email: 'asha@clinic.in' }, capabilities: {} } });
    }
    if (config.url === '/two-step') return answer(200, { data: { setup_required: twoStepRequired, reminder: false } });
    saved.push(config.data);
    return answer(201, { ok: 1 });
  };
});
afterEach(() => {
  cleanup();
  apiClient.defaults.adapter = original;
  localStorage.clear();
  sessionStorage.clear();
  useAuthStore.setState({ twoStepSetupRequired: false });
});

function Note() {
  const [text, setText] = useState('');
  const [done, setDone] = useState(false);
  return (
    <>
      <textarea aria-label="note" value={text} onChange={(e) => setText(e.target.value)} />
      <button onClick={() => void apiClient.post('/assessments', { text }).then(() => setDone(true))}>Save draft</button>
      {done ? <p>saved</p> : null}
    </>
  );
}

describe('BT-B8: the session ends while a note is typed', () => {
  it('keeps the text, asks for the password, saves the note', async () => {
    render(<AuthGuard><Note /></AuthGuard>);
    fireEvent.change(await screen.findByLabelText('note'), { target: { value: 'twenty minutes of typing' } });
    valid = 'ended';
    fireEvent.click(screen.getByText('Save draft'));
    await screen.findByText('Your session has ended');
    expect((screen.getByLabelText('note') as HTMLTextAreaElement).value).toBe('twenty minutes of typing');
    expect(JSON.stringify({ ...localStorage, ...sessionStorage })).not.toContain('twenty');

    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'wrong' } });
    fireEvent.click(screen.getByRole('button', { name: 'Continue' }));
    await screen.findByText('Incorrect email or password.');
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'right' } });
    fireEvent.click(screen.getByRole('button', { name: 'Continue' }));
    await screen.findByText('saved');
    expect(saved).toEqual(['{"text":"twenty minutes of typing"}']);
    expect(screen.queryByText('Your session has ended')).toBeNull();
    expect((screen.getByLabelText('note') as HTMLTextAreaElement).value).toBe('twenty minutes of typing');
  });

  it('does not ask on the forced two-step screen, which cannot show the dialog', async () => {
    twoStepRequired = true;
    render(
      <QueryClientProvider client={new QueryClient()}>
        <AuthGuard><Note /></AuthGuard>
      </QueryClientProvider>,
    );
    await screen.findByTestId('force-two-step-setup');
    expect(canReauthenticate()).toBe(false);
  });
});

describe('S-login-msg: the wrong-password message', () => {
  it('stays under the form until the next try', async () => {
    localStorage.clear();
    render(<LoginPage />);
    fireEvent.change(await screen.findByLabelText('Email Address'), { target: { value: 'asha@clinic.in' } });
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'wrong' } });
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    expect((await screen.findByTestId('login-error')).textContent).toBe('Incorrect email or password.');
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'right' } });
    expect(screen.getByTestId('login-error')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    await waitFor(() => expect(screen.queryByTestId('login-error')).toBeNull());
  });
});
