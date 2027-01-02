// @vitest-environment jsdom
import React from 'react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { AxiosError, AxiosHeaders, type AxiosResponse } from 'axios';
import { apiClient } from '../../lib/api-client';
import { ReauthDialog } from './ReauthDialog';

const token = (sub: string, clinic = 'c1') => `h.${btoa(JSON.stringify({ sub, clinic_id: clinic }))}.s`;
const person = { userId: 'u1', clinicId: 'c1', email: 'asha@clinic.in' };
const original = apiClient.defaults.adapter;
let sent: Array<{ url?: string; body: Record<string, unknown> }>;

function server(...steps: Array<{ status: number; data: unknown }>) {
  sent = [];
  apiClient.defaults.adapter = async (config) => {
    if (!config.url?.startsWith('/auth/login')) throw new AxiosError('x', 'ERR_NETWORK', config);
    sent.push({ url: config.url, body: JSON.parse(config.data) });
    const step = steps[Math.min(sent.length, steps.length) - 1];
    const response = { ...step, statusText: '', headers: new AxiosHeaders(), config } as AxiosResponse;
    if (step.status >= 400) throw new AxiosError('Request failed with status code 400', 'E', config, null, response);
    return response;
  };
}
beforeEach(() => localStorage.setItem('token', 'old'));
afterEach(() => {
  cleanup();
  apiClient.defaults.adapter = original;
  localStorage.clear();
});
const type = (label: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const go = () => fireEvent.click(screen.getByRole('button', { name: 'Continue' }));

it('signs the same person in to the same clinic', async () => {
  server({ status: 200, data: { data: { access_token: token('u1') } } });
  const done = vi.fn();
  render(<ReauthDialog person={person} onDone={done} />);
  type('Password', 'secret');
  go();
  await waitFor(() => expect(done).toHaveBeenCalledWith(true));
  expect(sent[0].body).toEqual({ email: 'asha@clinic.in', password: 'secret', clinic_id: 'c1' });
  expect(localStorage.getItem('token')).toBe(token('u1'));
});

it('a wrong password stays in the dialog and keeps the page', async () => {
  server({ status: 401, data: { detail: 'Incorrect email or password.' } });
  const done = vi.fn();
  render(<ReauthDialog person={person} onDone={done} />);
  type('Password', 'wrong');
  go();
  expect((await screen.findByRole('alert')).textContent).toBe('Incorrect email or password.');
  expect(done).not.toHaveBeenCalled();
  expect(localStorage.getItem('token')).toBe('old');
});

it('an answer for another person or clinic is not used', async () => {
  for (const other of [token('u2'), token('u1', 'c2')]) {
    server({ status: 200, data: { data: { access_token: other } } });
    const done = vi.fn();
    render(<ReauthDialog person={person} onDone={done} />);
    type('Password', 'secret');
    go();
    await screen.findByRole('alert');
    expect(done).not.toHaveBeenCalled();
    expect(localStorage.getItem('token')).toBe('old');
    cleanup();
  }
});

it('two-step sign-in asks for the code', async () => {
  server(
    { status: 400, data: { detail: { code: 'TWO_STEP_CODE_REQUIRED', message: 'x', challenge_token: 'ch' } } },
    { status: 400, data: { detail: { code: 'TWO_STEP_CODE_INCORRECT', message: 'That code did not work.' } } },
    { status: 200, data: { data: { access_token: token('u1') } } },
  );
  const done = vi.fn();
  render(<ReauthDialog person={person} onDone={done} />);
  type('Password', 'secret');
  go();
  await screen.findByLabelText('Code');
  type('Code', '111 111');
  go();
  await screen.findByText('That code did not work.');
  type('Code', '222222');
  go();
  await waitFor(() => expect(done).toHaveBeenCalledWith(true));
  expect(sent[2]).toEqual({ url: '/auth/login/code', body: { challenge_token: 'ch', clinic_id: 'c1', code: '222222' } });
});

it('Escape does not reach the form behind it', () => {
  server({ status: 200, data: {} });
  const behind = vi.fn();
  window.addEventListener('keydown', behind);
  render(<ReauthDialog person={person} onDone={vi.fn()} />);
  fireEvent.keyDown(document.body, { key: 'Escape' });
  expect(behind).not.toHaveBeenCalled();
  window.removeEventListener('keydown', behind);
});
