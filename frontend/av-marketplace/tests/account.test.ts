import { beforeEach, describe, expect, it, vi } from 'vitest';
import { accountTools } from '../lib/account';
import { isSameOrigin, tokenSecondsLeft } from '../lib/server/session';
import { readStep, signInApi } from '../lib/sign-in';
import { mapTools } from '../lib/store-map';
import { tools } from './fixtures.mjs';

const jar = vi.hoisted(() => ({ get: vi.fn(), set: vi.fn() }));
vi.mock('next/headers', () => ({ cookies: async () => jar }));
import { GET as proxy } from '../app/api/platform/[...segments]/route';
import { POST as openSession } from '../app/api/session/login/route';
import { POST as closeSession } from '../app/api/session/logout/route';

const token = (seconds: number) => `h.${Buffer.from(JSON.stringify({ exp: Math.floor(Date.now() / 1000) + seconds })).toString('base64url')}.s`;
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });

describe('sign-in answers', () => {
  const detail = (code: string, more = {}) => ({ detail: { code, message: 'x', ...more } });
  const workspaces = [{ clinic_id: 'c1', name: 'One', role: 'admin' }, { clinic_id: 'c2', name: 'Two', role: 'admin' }];

  it('reads every step', () => {
    expect(readStep(200, { data: { access_token: 't' } })).toEqual({ kind: 'token', token: 't' });
    expect(readStep(200, { data: { access_token: 't', must_change_password: true } })).toEqual({ kind: 'crm', reason: 'password' });
    expect(readStep(200, { data: { access_token: 't', two_step_setup_required: true } })).toEqual({ kind: 'crm', reason: 'two-step' });
    expect(readStep(400, detail('TWO_STEP_CODE_REQUIRED', { challenge_token: 'ch' }))).toEqual({ kind: 'code', challenge: 'ch' });
    const clinics = [{ clinicId: 'c1', name: 'One' }, { clinicId: 'c2', name: 'Two' }];
    expect(readStep(400, detail('WORKSPACE_SELECTION_REQUIRED', { workspaces }))).toEqual({ kind: 'clinics', clinics, challenge: null });
    expect(readStep(400, detail('WORKSPACE_SELECTION_REQUIRED', { workspaces, challenge_token: 'v' }))).toEqual({ kind: 'clinics', clinics, challenge: 'v' });
    expect(readStep(401, detail('SIGN_IN_AGAIN'))).toEqual({ kind: 'again' });
    expect(readStep(403, { data: null, meta: { error: { code: 'TWO_STEP_SETUP_REQUIRED' } } })).toEqual({ kind: 'crm', reason: 'two-step' });
    expect(readStep(400, detail('TWO_STEP_CODE_INCORRECT'))).toMatchObject({ kind: 'message', text: expect.stringContaining('code did not work') });
    expect(readStep(400, detail('TEMP_PASSWORD_EXPIRED'))).toEqual({ kind: 'message', text: 'This temporary password has expired. Use "Forgot password?" on the CRM sign-in page, or contact AV support.' });
    expect(readStep(401, { detail: 'Incorrect email or password' })).toMatchObject({ text: 'The email or password is not correct.' });
    expect(readStep(429, detail('RATE_LIMITED'))).toMatchObject({ text: expect.stringContaining('wait') });
    for (const [status, body] of [[500, null], [200, {}], [400, detail('TWO_STEP_CODE_REQUIRED')]] as const) expect(readStep(status, body)).toMatchObject({ kind: 'message' });
  });

  it('sends each step to the right place', async () => {
    const calls: { url: string; body: unknown; credentials: string }[] = [];
    const send = (async (url: string, init: RequestInit) => { calls.push({ url, body: JSON.parse(init.body as string), credentials: init.credentials }); return json(200, { data: { access_token: 't' } }); }) as typeof fetch;
    const api = signInApi('https://api.example', send);
    await api.password(' a@b.in ', 'pw');
    await api.password('a@b.in', 'pw', 'c1');
    await api.code('ch', '123456', false);
    await api.code('ch', 'ABCDE-FGHJK ', true);
    await api.clinic('v', 'c2');
    expect(await api.open('tok')).toBeNull();
    const base = 'https://api.example/api/v1/auth/';
    expect(calls).toEqual([
      { url: `${base}login`, body: { email: 'a@b.in', password: 'pw' }, credentials: 'omit' },
      { url: `${base}login`, body: { email: 'a@b.in', password: 'pw', clinic_id: 'c1' }, credentials: 'omit' },
      { url: `${base}login/code`, body: { challenge_token: 'ch', code: '123456' }, credentials: 'omit' },
      { url: `${base}login/code`, body: { challenge_token: 'ch', recovery_code: 'ABCDE-FGHJK' }, credentials: 'omit' },
      { url: `${base}login/code`, body: { challenge_token: 'v', clinic_id: 'c2' }, credentials: 'omit' },
      { url: '/api/session/login', body: { token: 'tok' }, credentials: 'same-origin' },
    ]);
  });

  it('stays calm without an address or a connection', async () => {
    expect(await signInApi(undefined).password('a', 'b')).toMatchObject({ kind: 'message' });
    expect(await signInApi('https://api.example', (async () => { throw new Error(); }) as typeof fetch).password('a', 'b')).toMatchObject({ kind: 'message' });
  });
});

describe('own routes', () => {
  const request = (headers: Record<string, string>, body?: unknown) => new Request('https://store.example/api/session/login', { method: 'POST', headers: { host: 'store.example', ...headers }, body: body ? JSON.stringify(body) : undefined });
  const own = { origin: 'https://store.example', 'sec-fetch-site': 'same-origin' };
  const backend = vi.fn();
  beforeEach(() => { vi.clearAllMocks(); vi.stubGlobal('fetch', backend); vi.stubEnv('BACKEND_API_URL', 'https://api.example'); });

  it('accepts only requests from this website', () => {
    expect(isSameOrigin(request(own))).toBe(true);
    expect(isSameOrigin(request({ origin: 'https://store.example' }))).toBe(true);
    for (const headers of [{}, { origin: 'null' }, { origin: 'https://evil.example' }, { origin: 'https://store.example.evil.example' }, { ...own, 'sec-fetch-site': 'same-site' }, { ...own, 'sec-fetch-site': 'cross-site' }]) expect(isSameOrigin(request(headers))).toBe(false);
  });

  it('refuses another website before calling the API', async () => {
    expect((await openSession(request({ origin: 'https://evil.example' }, { token: token(600) }))).status).toBe(403);
    expect((await closeSession(request({ origin: 'https://evil.example' }))).status).toBe(403);
    expect(backend).not.toHaveBeenCalled();
    expect(jar.set).not.toHaveBeenCalled();
  });

  it('sets the cookie only for a token the API accepts, never longer than the token', async () => {
    backend.mockResolvedValue(json(200, { data: {} }));
    const value = token(600);
    expect((await openSession(request(own, { token: value }))).status).toBe(200);
    expect(backend.mock.calls[0][0]).toBe('https://api.example/api/v1/me');
    const [name, stored, options] = jar.set.mock.calls[0];
    expect([name, stored]).toEqual(['av_platform_session', value]);
    expect(options).toMatchObject({ httpOnly: true, sameSite: 'lax', path: '/' });
    expect(options.maxAge).toBeLessThanOrEqual(600);
    expect(options.maxAge).toBeGreaterThan(590);
  });

  it('sets no cookie in every other case', async () => {
    for (const status of [401, 403, 500]) {
      backend.mockResolvedValue(json(status, { data: null, meta: { error: { code: 'PASSWORD_CHANGE_REQUIRED' } } }));
      expect((await openSession(request(own, { token: token(600) }))).status).toBe(status === 500 ? 503 : status);
    }
    backend.mockClear();
    for (const bad of [token(-5), 'x', 'a.b.c', undefined]) expect((await openSession(request(own, { token: bad }))).status).toBe(401);
    expect(backend).not.toHaveBeenCalled();
    expect(jar.set).not.toHaveBeenCalled();
    expect(tokenSecondsLeft(`h.${Buffer.from('{}').toString('base64url')}.s`)).toBeNull();
  });

  it('reads only the three allowed paths', async () => {
    const read = (path: string) => proxy(new Request('https://store.example/'), { params: Promise.resolve({ segments: path.split('/') }) });
    jar.get.mockReturnValue({ value: 'tok' });
    backend.mockImplementation(async () => json(200, { data: [] }));
    for (const path of ['me', 'marketplace/installed', 'subscriptions/mine']) expect((await read(path)).status).toBe(200);
    for (const path of ['marketplace/products', 'patients', 'me/', '../me', 'subscriptions/mine/x']) expect((await read(path)).status).toBe(404);
    expect(backend).toHaveBeenCalledTimes(3);
  });

  it('a 401 of subscriptions/mine does not sign anyone out', async () => {
    const read = (path: string) => proxy(new Request('https://store.example/'), { params: Promise.resolve({ segments: path.split('/') }) });
    jar.get.mockReturnValue({ value: 'tok' });
    backend.mockImplementation(async () => json(401, {}));
    await read('subscriptions/mine');
    expect(jar.set).not.toHaveBeenCalled();
    await read('me');
    expect(jar.set).toHaveBeenCalledWith('av_platform_session', '', expect.objectContaining({ maxAge: 0 }));
  });
});

describe('account tools', () => {
  const row = (product_key: string, more = {}) => ({ product_key, name: product_key, is_effective: true, valid_until: null, ...more });
  const store = mapTools(tools);
  const notes = (installed: unknown, status: number, data: unknown = null) => accountTools(installed, { status, data }, store).map((tool) => `${tool.name}: ${tool.note}`);

  it('lists working tools only, without exercise-prescription', () => {
    expect(notes([row('crm'), row('posture-tool', { is_effective: false }), row('exercise-prescription')], 404)).toEqual(['CRM: Active']);
  });

  it('uses the paid date of the subscription, else the end date', () => {
    const installed = [row('crm', { valid_until: '2027-01-30T00:00:00+05:30' }), row('posture-tool', { valid_until: '2027-02-10T00:00:00+05:30' })];
    const mine = { subscriptions: [
      { paid_until: '2026-12-23T00:00:00+05:30', tools: [{ id: 'crm' }] },
      { paid_until: '2027-01-23T00:00:00+05:30', tools: [{ id: 'crm' }] },
      { paid_until: null, tools: [{ id: 'posture-tool' }] },
    ] };
    expect(notes(installed, 200, mine)).toEqual(['CRM: Paid until 23/01/2027', 'Posture Analysis: Paid until 10/02/2027']);
    for (const status of [401, 404, 503]) expect(notes(installed, status)[0]).toBe('CRM: Paid until 30/01/2027');
    expect(notes(installed, 403)[0]).toBe('CRM: Active');
  });
});
