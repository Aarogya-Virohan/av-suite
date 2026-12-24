import { beforeEach, describe, expect, it, vi } from 'vitest';

const jar = vi.hoisted(() => ({ get: vi.fn(), set: vi.fn() }));
vi.mock('next/headers', () => ({ cookies: async () => jar }));
import { GET, maxDuration, POST } from '../app/api/platform/[...segments]/route';

const ID = '4a0c2a4e-6f0e-4a39-9d0e-0d8a5f0f7a11';
const CART = { tools: ['posture-tool'], billing_period: 'monthly', expected_total_paise: 118000 };
const PROOF = { razorpay_payment_id: 'pay_1', razorpay_signature: 'abc' };
const own = { host: 'store.example', origin: 'https://store.example', 'sec-fetch-site': 'same-origin' };
const context = (path: string) => ({ params: Promise.resolve({ segments: path.split('/') }) });
const get = (path: string) => GET(new Request(`https://store.example/api/platform/${path}`), context(path));
const post = (path: string, body?: unknown, headers: Record<string, string> = own) => POST(new Request('https://store.example/x', { method: 'POST', headers, body: body === undefined ? undefined : typeof body === 'string' ? body : JSON.stringify(body) }), context(path));
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });

const backend = vi.fn();
beforeEach(() => {
  vi.clearAllMocks();
  vi.stubGlobal('fetch', backend);
  vi.stubEnv('BACKEND_API_URL', 'https://api.example');
  jar.get.mockReturnValue({ value: 'tok' });
  backend.mockImplementation(async () => json(200, { data: {} }));
});

describe('server route for a signed-in clinic', () => {
  it('passes on the exact pairs of method and path', async () => {
    for (const path of ['me', 'marketplace/installed', 'subscriptions/mine', 'subscriptions/invoices', `subscriptions/${ID}/payment-link`]) expect((await get(path)).status).toBe(200);
    expect((await post('subscriptions/checkout', CART)).status).toBe(200);
    expect((await post(`subscriptions/checkout/${ID}/confirm`, PROOF)).status).toBe(200);
    expect((await post(`subscriptions/${ID}/cancel`)).status).toBe(200);
    expect(backend.mock.calls.map(([url, init]) => `${init.method} ${url}`)).toEqual([
      'GET https://api.example/api/v1/me', 'GET https://api.example/api/v1/marketplace/installed', 'GET https://api.example/api/v1/subscriptions/mine', 'GET https://api.example/api/v1/subscriptions/invoices',
      `GET https://api.example/api/v1/subscriptions/${ID}/payment-link`, 'POST https://api.example/api/v1/subscriptions/checkout', `POST https://api.example/api/v1/subscriptions/checkout/${ID}/confirm`, `POST https://api.example/api/v1/subscriptions/${ID}/cancel`,
    ]);
    for (const [, init] of backend.mock.calls) expect(init.headers.Authorization).toBe('Bearer tok');
    expect(maxDuration).toBe(60);
  });

  it('refuses every other path, method and id', async () => {
    const gets = ['subscriptions/checkout', `subscriptions/checkout/${ID}/confirm`, `subscriptions/${ID}/cancel`, `subscriptions/${ID}`, 'subscriptions/x/payment-link', `subscriptions/${ID}x/payment-link`, `subscriptions/${ID}/payment-link/x`, 'subscriptions/invoices/1/pdf', `subscriptions/invoices/${ID}`, `subscriptions/invoices/${ID}/pdf/x`, `patients/${ID}/payment-link`, 'subscriptions/public/plans', 'patients', '../me'];
    const posts = ['me', 'subscriptions/mine', 'subscriptions/checkout/', 'subscriptions/checkout/x/confirm', `subscriptions/checkout/${ID}`, 'subscriptions/x/cancel', `subscriptions/${ID}/payment-link`, 'subscriptions/../x/cancel', 'subscriptions/public/checkout', 'auth/login', `clinics/${ID}/cancel`];
    for (const path of gets) expect([path, (await get(path)).status]).toEqual([path, 404]);
    for (const path of posts) expect([path, (await post(path, CART)).status]).toEqual([path, 404]);
    expect(backend).not.toHaveBeenCalled();
  });

  it('refuses a POST from another website before anything else', async () => {
    for (const headers of [{ host: 'store.example' }, { ...own, origin: 'https://evil.example' }, { ...own, 'sec-fetch-site': 'cross-site' }]) {
      for (const [path, body] of [['subscriptions/checkout', CART], [`subscriptions/checkout/${ID}/confirm`, PROOF], [`subscriptions/${ID}/cancel`, undefined]] as const) expect((await post(path, body, headers)).status).toBe(403);
    }
    expect(backend).not.toHaveBeenCalled();
    expect(jar.get).not.toHaveBeenCalled();
  });

  it('passes on only the expected body', async () => {
    await post('subscriptions/checkout', { ...CART, billing_state: 'Delhi', clinic_id: 'other', plan_id: 'x' });
    await post(`subscriptions/checkout/${ID}/confirm`, { ...PROOF, extra: 1 });
    await post(`subscriptions/${ID}/cancel`, { anything: 1 });
    expect(backend.mock.calls.map(([, init]) => init.body && JSON.parse(init.body))).toEqual([{ ...CART, billing_state: 'Delhi' }, PROOF, undefined]);
    backend.mockClear();
    for (const body of [undefined, 'x', '[]', {}, { ...CART, tools: [] }, { ...CART, tools: 'crm' }, { ...CART, tools: ['../x'] }, { ...CART, tools: Array(21).fill('crm') }, { ...CART, billing_period: 'weekly' }, { ...CART, expected_total_paise: 1.5 }, { ...CART, expected_total_paise: '1' }, { ...CART, billing_state: 7 }, `${JSON.stringify(CART)}${' '.repeat(5000)}`]) expect((await post('subscriptions/checkout', body)).status).toBe(422);
    for (const body of [{}, { ...PROOF, razorpay_signature: '' }, { ...PROOF, razorpay_payment_id: 'x'.repeat(65) }]) expect((await post(`subscriptions/checkout/${ID}/confirm`, body)).status).toBe(422);
    expect(backend).not.toHaveBeenCalled();
  });

  it('asks for a sign-in without a cookie, and keeps the cookie after a 401 of a payment route', async () => {
    jar.get.mockReturnValue(undefined);
    expect((await post('subscriptions/checkout', CART)).status).toBe(401);
    expect(backend).not.toHaveBeenCalled();
    jar.get.mockReturnValue({ value: 'tok' });
    backend.mockImplementation(async () => json(401, {}));
    expect((await post('subscriptions/checkout', CART)).status).toBe(401);
    expect(jar.set).not.toHaveBeenCalled();
  });

  it('keeps an error code of the API and hides any other failure', async () => {
    const coded = { data: null, meta: { error: { code: 'PAYMENT_PROVIDER_UNAVAILABLE', message: 'm', details: {} } } };
    backend.mockImplementation(async () => json(502, coded));
    const kept = await post(`subscriptions/${ID}/cancel`);
    expect([kept.status, await kept.json()]).toEqual([502, coded]);
    backend.mockImplementation(async () => new Response('<h1>trace</h1>', { status: 500 }));
    const hidden = await get('subscriptions/mine');
    expect([hidden.status, await hidden.json()]).toEqual([503, { detail: 'Not available right now.' }]);
    backend.mockRejectedValue(new Error('timeout'));
    expect((await post(`subscriptions/${ID}/cancel`)).status).toBe(503);
  });

  it('passes an invoice on as a file', async () => {
    const path = `subscriptions/invoices/${ID}/pdf`;
    const file = (type: string, name: string) => backend.mockImplementation(async () => new Response('%PDF-1.4', { status: 200, headers: { 'Content-Type': type, 'Content-Disposition': name } }));
    file('application/pdf', 'attachment; filename="AV-0001.pdf"');
    const answer = await get(path);
    expect(await answer.text()).toBe('%PDF-1.4');
    expect(Object.fromEntries(answer.headers)).toMatchObject({ 'content-type': 'application/pdf', 'content-disposition': 'attachment; filename="AV-0001.pdf"', 'cache-control': 'no-store', 'x-content-type-options': 'nosniff' });
    file('application/pdf', 'inline; filename="a/b"');
    expect((await get(path)).headers.get('content-disposition')).toBe('attachment; filename="invoice.pdf"');
    file('text/html', '');
    expect((await get(path)).status).toBe(503);
    backend.mockImplementation(async () => json(404, { detail: 'Not Found' }));
    expect((await get(path)).status).toBe(404);
  });
});
