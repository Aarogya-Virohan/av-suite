import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AxiosError, AxiosHeaders, type AxiosResponse, type InternalAxiosRequestConfig } from 'axios';
import { apiClient } from './api-client';
import { setReauthHandler } from './api-client-reauth';
import { useAuthStore } from '../store';

const token = (sub: string, n = 1) => `h.${btoa(JSON.stringify({ sub, clinic_id: 'c1', n }))}.s`;
const original = apiClient.defaults.adapter;
let sent: InternalAxiosRequestConfig[];

/** One step per request that really leaves the browser: a status, or 'lost' for no answer. */
function server(...steps: Array<{ status: number; data?: unknown } | 'lost'>) {
  sent = [];
  apiClient.defaults.adapter = async (config) => {
    sent.push(config);
    const step = steps[Math.min(sent.length, steps.length) - 1];
    await new Promise((r) => setTimeout(r, 5));
    if (step === 'lost') throw new AxiosError('Network Error', 'ERR_NETWORK', config);
    const response = { status: step.status, statusText: '', headers: new AxiosHeaders(), config, data: JSON.stringify(step.data ?? { ok: 1 }) } as AxiosResponse;
    if (step.status >= 400) throw new AxiosError('Request failed with status code ' + step.status, 'ERR', config, null, response);
    return response;
  };
}
const ok = { status: 201 };
const quiet = (p: Promise<unknown>) => p.catch((e) => e);

beforeEach(() => {
  localStorage.setItem('token', token('u1'));
  useAuthStore.getState().logout();
  localStorage.setItem('token', token('u1'));
});
afterEach(() => {
  apiClient.defaults.adapter = original;
  setReauthHandler(null);
  localStorage.clear();
});

describe('the session ends while a form is open (BT-B8)', () => {
  it('asks once, then sends every failed request again with the new token', async () => {
    server({ status: 401 }, { status: 401 }, ok, ok);
    const ask = vi.fn(async () => {
      localStorage.setItem('token', token('u1', 2));
      return true;
    });
    setReauthHandler(ask);
    const [a, b] = await Promise.all([apiClient.post('/leads', { note: 'typed' }), apiClient.get('/patients')]);
    expect([a.status, b.status]).toEqual([201, 201]);
    expect(ask).toHaveBeenCalledTimes(1);
    const again = sent.slice(2).find((c) => c.method === 'post');
    expect(again?.data).toBe('{"note":"typed"}');
    expect(again?.headers.get('Authorization')).toBe(`Bearer ${token('u1', 2)}`);
  });

  it('does not ask when the same person is already signed in again in another tab', async () => {
    server({ status: 401 }, ok);
    const ask = vi.fn(async () => true);
    setReauthHandler(ask);
    const p = apiClient.post('/leads', { a: 1 });
    await Promise.resolve();
    setTimeout(() => localStorage.setItem('token', token('u1', 3)), 1);
    expect((await p).status).toBe(201);
    expect(ask).not.toHaveBeenCalled();
  });

  it('gives the error back when the person signs out instead', async () => {
    server({ status: 401 });
    setReauthHandler(async () => false);
    expect(await quiet(apiClient.post('/leads', { a: 1 }))).toBeInstanceOf(AxiosError);
    expect(sent).toHaveLength(1);
  });
});
