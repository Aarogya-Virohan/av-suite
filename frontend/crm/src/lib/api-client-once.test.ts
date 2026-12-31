import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { AxiosError, AxiosHeaders, type AxiosResponse, type InternalAxiosRequestConfig } from 'axios';
import { apiClient } from './api-client';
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
const key = (i: number) => sent[i].headers.get('Idempotency-Key');
const ok = { status: 201 };
const quiet = (p: Promise<unknown>) => p.catch((e) => e);

beforeEach(() => {
  localStorage.setItem('token', token('u1'));
  useAuthStore.getState().logout();
  localStorage.setItem('token', token('u1'));
});
afterEach(() => {
  apiClient.defaults.adapter = original;
  localStorage.clear();
});

describe('the key of a new record (BT-B5)', () => {
  it('is sent again after a lost answer, and a later save gets a new one', async () => {
    server('lost', ok, ok);
    await quiet(apiClient.post('/payments', { a: 1 }));
    await apiClient.post('/payments', { a: 1 });
    await apiClient.post('/payments', { a: 1 });
    expect(key(0)).toMatch(/^[\w-]{16,80}$/);
    expect(key(1)).toBe(key(0));
    expect(key(2)).not.toBe(key(0));
  });

  it('is kept for a changed form too, so the server can say that the first one was saved', async () => {
    server('lost', { status: 409, data: { detail: { code: 'ALREADY_SAVED', message: 'Your first save went through.' } } }, ok);
    await quiet(apiClient.post('/leads', { a: 1 }));
    const err = await quiet(apiClient.post('/leads', { a: 2 }));
    expect((err as Error).message).toBe('Your first save went through.');
    await apiClient.post('/leads', { a: 2 });
    expect(key(1)).toBe(key(0));
    expect(key(2)).not.toBe(key(0));
  });

  it('is kept after 5xx and STILL_SAVING, not after a refusal', async () => {
    server({ status: 502 }, { status: 409, data: { detail: { code: 'STILL_SAVING', message: 'x' } } }, { status: 422 }, ok);
    for (let i = 0; i < 4; i++) await quiet(apiClient.post('/patients', { a: 1 }));
    expect(key(1)).toBe(key(0));
    expect(key(2)).toBe(key(0));
    expect(key(3)).not.toBe(key(0));
  });

  it('is only for routes that create a record', async () => {
    server(ok);
    await apiClient.post('/auth/login', {});
    await apiClient.post('/users', {});
    await apiClient.patch('/patients/1', {});
    await apiClient.get('/patients');
    expect(sent.every((c) => !c.headers.has('Idempotency-Key'))).toBe(true);
  });

  it('does not pass to another person or survive a sign-out', async () => {
    server('lost', 'lost', ok);
    await quiet(apiClient.post('/leads', { a: 1 }));
    localStorage.setItem('token', token('u2'));
    await quiet(apiClient.post('/leads', { a: 1 }));
    useAuthStore.getState().logout();
    localStorage.setItem('token', token('u2'));
    await apiClient.post('/leads', { a: 1 });
    expect(new Set([key(0), key(1), key(2)]).size).toBe(3);
  });

  it('works for the public form with files', async () => {
    server('lost', ok);
    const url = '/booking/request?clinic_id=5';
    const form = () => {
      const f = new FormData();
      f.append('data', '{}');
      return f;
    };
    await quiet(apiClient.post(url, form(), { headers: { 'Content-Type': 'multipart/form-data' } }));
    await apiClient.post(url, form(), { headers: { 'Content-Type': 'multipart/form-data' } });
    expect(key(0)).toBeTruthy();
    expect(key(1)).toBe(key(0));
  });

  it('two different saves at the same time have two keys', async () => {
    server('lost', ok, ok);
    await quiet(apiClient.post('/leads', { a: 1 }));
    await Promise.all([apiClient.post('/leads', { a: 1 }), apiClient.post('/leads', { a: 9 })]);
    expect(key(1)).toBe(key(0));
    expect(key(2)).not.toBe(key(0));
  });
});

describe('double click (BT-B6)', () => {
  it('an identical write that is running is sent once and both callers get the answer', async () => {
    server({ status: 201, data: { data: { id: 7 } } });
    const [a, b] = await Promise.all([apiClient.post('/leads/x', { a: 1 }), apiClient.post('/leads/x', { a: 1 })]);
    expect(sent).toHaveLength(1);
    expect(a.data).toEqual({ data: { id: 7 } });
    expect(b.data).toEqual({ data: { id: 7 } });
    await apiClient.post('/leads/x', { a: 1 });
    expect(sent).toHaveLength(2);
  });

  it('both callers get the same error', async () => {
    server({ status: 400, data: { detail: 'No.' } });
    const errs = await Promise.all([quiet(apiClient.patch('/x', { a: 1 })), quiet(apiClient.patch('/x', { a: 1 }))]);
    expect(errs.map((e) => (e as Error).message)).toEqual(['No.', 'No.']);
    expect(sent).toHaveLength(1);
  });

  it('other bodies, other addresses, reads and files are not joined', async () => {
    server(ok);
    const files = { headers: { 'Content-Type': 'multipart/form-data' } };
    await Promise.all([
      apiClient.post('/x', { a: 1 }), apiClient.post('/x', { a: 2 }), apiClient.post('/y', { a: 1 }), apiClient.put('/x', { a: 1 }),
      apiClient.get('/x'), apiClient.get('/x'),
      apiClient.post('/x', new FormData(), files), apiClient.post('/x', new FormData(), files),
    ]);
    expect(sent).toHaveLength(8);
  });
});
