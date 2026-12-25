// A small stand-in for the subscription routes (docs/marketplace/SUBSCRIPTIONS_API.md)
// and the sign-in of two made-up users. All prices are made up. Used by the tests
// and by tests/fake-api.mjs; the app never imports this file.
const BASE = '/api/v1/subscriptions';
const NAMES = { crm: 'CRM', 'exercise-library': 'Exercise Library', 'posture-tool': 'Posture Analysis', 'psycho-social-screening': 'Psychosocial Screening' };
const PRICES = {
  monthly: { crm: 90000, 'exercise-library': 150000, 'posture-tool': 100000 },
  yearly: { crm: 900000, 'posture-tool': 1000000 },
};
const PROOF = 'signed';
const ok = (data, status = 200) => ({ status, body: { data, meta: {} } });
export const refusal = (status, code, details = {}, message = `Words of ${code}.`) => ({ status, body: { data: null, meta: { error: { code, message, details } } } });
const uuid = (number) => `00000000-0000-4000-8000-${String(number).padStart(12, '0')}`;
export const fakeToken = (user, seconds = 3600) => `h.${Buffer.from(JSON.stringify({ user, exp: Math.floor(Date.now() / 1000) + seconds })).toString('base64url')}.s`;

export function invoiceList() {
  return { invoices: [
    { id: uuid(901), number: 'AV-0002', issued_at: '2026-12-01T10:00:00+05:30', description: 'Posture Analysis (monthly)', total_paise: 118000, currency: 'INR', refunded_paise: 0 },
    { id: uuid(900), number: 'AV-0001', issued_at: '2026-11-01T10:00:00+05:30', description: 'CRM (monthly)', total_paise: 106200, currency: 'INR', refunded_paise: 6200 },
  ] };
}

export function subscription(over = {}) {
  return { id: uuid(500), plan_name: 'Posture Analysis (monthly)', billing_period: 'monthly', billing_interval: 1, total_paise: 118000, currency: 'INR', tools: [{ id: 'posture-tool', name: 'Posture Analysis' }], status: 'active', paid_until: '2027-01-24T10:00:00+00:00', cancel_at_period_end: false, can_cancel: true, payment_action: null, ...over };
}

/**
 * state: on (payments), prices, checkouts, mine, invoices (null = the route does not exist), mail
 * next(route, ...answers): the next answers of a route, for example next('quote', refusal(422, 'CART_ABOVE_LIMIT'))
 * calls: every request, as [route, body]
 */
export function createFakePay(over = {}) {
  const state = { on: true, prices: structuredClone(PRICES), checkouts: new Map(), mine: [], installed: ['posture-tool'], invoices: null, mail: 'sent', settle: 'ready', ...over };
  const queue = new Map();
  const calls = [];
  const next = (route, ...answers) => queue.set(route, [...(queue.get(route) ?? []), ...answers]);

  function quote({ tools, billing_period: period }) {
    const rows = [...tools].sort().map((id) => ({ id, name: NAMES[id], price_paise: state.prices[period]?.[id], price_version: 1 }));
    const missing = rows.filter((row) => !row.price_paise).map((row) => row.id);
    if (!rows.length) return refusal(422, 'CART_EMPTY');
    if (missing.length) return refusal(422, 'TOOL_PRICE_MISSING', { tools: missing });
    const price = rows.reduce((sum, row) => sum + row.price_paise, 0);
    const gst = Math.round(price * 0.18);
    return ok({ tools: rows, billing_period: period, billing_interval: 1, price_paise: price, discount_paise: 0, gst_rate: 18, gst_paise: gst, total_paise: price + gst, currency: 'INR' });
  }

  function checkout(body, kind) {
    const priced = quote(body);
    if (priced.status !== 200) return priced;
    if (priced.body.data.total_paise !== body.expected_total_paise) return refusal(409, 'PRICE_CHANGED', { quote: priced.body.data });
    const id = uuid(state.checkouts.size + 1);
    state.checkouts.set(id, { kind, status: 'waiting', tools: body.tools, email: body.email });
    return ok({ checkout_id: id, razorpay_subscription_id: `sub_${state.checkouts.size}`, razorpay_key_id: 'rzp_test_fake', plan_name: 'Tools', amount_paise: priced.body.data.total_paise, currency: 'INR', expires_at: new Date(Date.now() + 86_400_000).toISOString(), already_active: [] }, 201);
  }

  const mail = (entry) => ({ email: `${entry.email?.[0] ?? 'a'}***@example.com`, state: state.mail });
  const view = (id, entry) => ok({ checkout_id: id, status: entry.status, message: `Words of ${entry.status}.`, ...(entry.kind === 'new' && entry.status === 'ready' ? { login_mail: mail(entry) } : {}) });

  function confirm(id, entry, body) {
    if (body?.razorpay_signature !== PROOF) return refusal(400, 'PAYMENT_NOT_CONFIRMED');
    if (entry.status === 'waiting') {
      entry.status = state.settle;
      if (entry.kind === 'clinic' && state.settle === 'ready') state.mine.unshift(subscription({ id: uuid(600 + state.mine.length), tools: entry.tools.map((tool) => ({ id: tool, name: NAMES[tool] })) }));
    }
    return view(id, entry);
  }

  /** The name of the route and its answer, or null when it is not one of ours. */
  function route(method, path, body, user) {
    const at = `${method} ${path.startsWith(BASE) ? path.slice(BASE.length + 1) : path}`;
    const id = /checkout\/([^/]+)/.exec(at)?.[1];
    const entry = state.checkouts.get(id);
    const ofKind = (kind, run) => () => (entry?.kind === kind ? run() : refusal(404, 'NOT_FOUND'));
    const admin = (run) => () => (!user ? { status: 401, body: { detail: 'Not authenticated' } } : user !== 'admin' ? { status: 403, body: { detail: 'You do not have permission to perform this action.' } } : run());
    const own = (run) => admin(() => { const row = state.mine.find((sub) => at.includes(sub.id)); return row ? run(row) : refusal(404, 'NOT_FOUND'); });
    if (at === 'GET public/tool-prices') return ['prices', () => ok(Object.entries(state.prices).flatMap(([period, list]) => Object.entries(list).map(([tool, price]) => ({ id: tool, name: NAMES[tool], price_paise: price, price_version: 1, billing_period: period, billing_interval: 1, gst_rate: 18, gst_paise: Math.round(price * 0.18), total_paise: price + Math.round(price * 0.18), currency: 'INR' }))))];
    if (at === 'POST public/quote') return ['quote', () => quote(body)];
    if (at === 'POST public/checkout') return ['newCheckout', () => checkout(body, 'new')];
    if (/^POST public\/checkout\/[^/]+\/confirm$/.test(at)) return ['newConfirm', ofKind('new', () => confirm(id, entry, body))];
    if (/^POST public\/checkout\/[^/]+\/send-login$/.test(at)) return ['sendLogin', ofKind('new', () => ok({ login_mail: mail(entry) }))];
    if (/^GET public\/checkout\/[^/]+$/.test(at)) return ['newStatus', ofKind('new', () => view(id, entry))];
    if (at === 'POST checkout') return ['clinicCheckout', admin(() => checkout(body, 'clinic'))];
    if (/^POST checkout\/[^/]+\/confirm$/.test(at)) return ['clinicConfirm', admin(ofKind('clinic', () => confirm(id, entry, body)))];
    if (at === 'GET mine') return ['mine', admin(() => ok({ subscriptions: state.mine }))];
    if (at === 'GET invoices') return ['invoices', admin(() => (state.invoices ? ok(state.invoices) : { status: 404, body: { detail: 'Not Found' } }))];
    if (/^GET invoices\/[^/]+\/pdf$/.test(at)) return ['pdf', admin(() => ({ status: 200, pdf: '%PDF-1.4 fake' }))];
    if (/^POST [^/]+\/cancel$/.test(at)) return ['cancel', own((row) => { Object.assign(row, { status: 'ending', can_cancel: false, cancel_at_period_end: true, payment_action: null }); return ok(row); })];
    if (/^GET [^/]+\/payment-link$/.test(at)) return ['paymentLink', own((row) => (row.payment_action === 'update_payment' ? ok({ url: 'https://rzp.io/i/example' }) : refusal(409, 'PAYMENT_UPDATE_NOT_NEEDED')))];
    return null;
  }

  function identity(method, path, body, user) {
    if (method === 'POST' && path === '/api/v1/auth/login') {
      const name = { 'admin@example.com': 'admin', 'staff@example.com': 'staff' }[body?.email];
      return name ? ok({ access_token: fakeToken(name) }) : { status: 401, body: { detail: 'Incorrect email or password' } };
    }
    if (method !== 'GET' || !['/api/v1/me', '/api/v1/marketplace/installed'].includes(path)) return undefined;
    if (!user) return { status: 401, body: { detail: 'Not authenticated' } };
    if (path.endsWith('/me')) return ok({ active_workspace: { id: uuid(700), name: 'Example Physio', type: 'clinic', role: user === 'admin' ? 'admin' : 'therapist' } });
    return ok(state.installed.map((key) => ({ product_key: key, name: NAMES[key], is_effective: true, valid_until: null })));
  }

  /** undefined = not one of our paths. */
  function answer(method, path, body, token) {
    let user = null;
    try { user = JSON.parse(Buffer.from(token.split('.')[1], 'base64url').toString()).user; } catch { /* signed out */ }
    const person = identity(method, path, body, user);
    if (person) return person;
    if (!path.startsWith(`${BASE}/`)) return undefined;
    const found = route(method, path, body, user);
    if (!found) return undefined;
    const [name, run] = found;
    calls.push([name, body]);
    const planned = queue.get(name)?.shift();
    if (planned) return typeof planned === 'function' ? planned() : planned;
    return state.on ? run() : refusal(503, 'PAYMENTS_NOT_AVAILABLE');
  }

  return { state, next, calls, answer, called: (name) => calls.filter(([route]) => route === name).length };
}
