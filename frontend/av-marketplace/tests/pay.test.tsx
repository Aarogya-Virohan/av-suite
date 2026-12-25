import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { CartProvider } from '../components/store/Cart';
import { paidWords } from '../components/store/Paid';
import { cancelText, dateNote, Invoices } from '../components/store/Subscriptions';
import { invoiceRows, paymentLink, subscriptionRow, subscriptionRows } from '../lib/account';
import { checkForm, EMPTY_FORM, formBody, type BuyerForm } from '../lib/buyer-form';
import { cartCatalogue } from '../lib/cart';
import { itemsOfTools, payable, pricesWithout } from '../lib/cart-pay';
import { CONFIRMS, followClinic, followNewClinic, WAITS } from '../lib/follow';
import { payApi, readAnswer, readCheckout, readQuote, type Proof } from '../lib/pay-api';
import { problemText } from '../lib/pay-text';
import { createPayment, type Order, type PayEvents } from '../lib/payment';
import { mapPrices, sharedPeriods } from '../lib/prices';
import { loadRazorpay, RAZORPAY_SCRIPT, type RazorpayWindow } from '../lib/razorpay';
import { STATES } from '../lib/states';
import { mapEquipment, mapTools } from '../lib/store-map';
import { createFakePay, fakeToken, invoiceList, refusal, subscription } from './fake-pay.mjs';
import { equipment, tools } from './fixtures.mjs';

const FORM: BuyerForm = { clinic_name: ' Example Physio ', first_name: 'Asha', last_name: 'Rao', email: 'asha@example.com', email_again: 'ASHA@example.com', phone: '98765 43210', address: '1 Main Road', city: 'New Delhi', state: 'Delhi', pincode: '110001', gstin: '' };
const PROOF: Proof = { razorpay_payment_id: 'pay_1', razorpay_signature: 'signed' };
const newOrder = (over: Partial<Order> = {}): Order => ({ buyer: { kind: 'new', form: FORM }, tools: ['posture-tool'], slugs: ['posture'], period: 'monthly', total: 118000, ...over });
const clinicOrder = (over: Partial<Order> = {}): Order => newOrder({ buyer: { kind: 'clinic', clinicId: 'c1', state: null }, ...over });

/** The app's own calls against the fake API. Our server route is played by the token. */
function setup(over = {}, user = 'admin') {
  const fake = createFakePay(over);
  const urls: { url: string; credentials: string }[] = [];
  const send = (async (url: string, init: RequestInit) => {
    urls.push({ url, credentials: init.credentials });
    const own = url.startsWith('/api/platform/');
    const answer = fake.answer(init.method, own ? url.replace('/api/platform/', '/api/v1/') : new URL(url).pathname, init.body ? JSON.parse(init.body as string) : undefined, own ? fakeToken(user) : '');
    if (answer.status === 0) throw new Error('offline');
    return new Response(JSON.stringify(answer.body), { status: answer.status });
  }) as typeof fetch;
  return { ...fake, urls, api: payApi('https://api.example/', send) };
}

/** A payment window that the test closes or pays in. */
function fakeWindow() {
  const opened: { options: Record<string, any> }[] = [];
  const log: string[] = [];
  class Razorpay { constructor(private options: object) {} open() { log.push('window'); opened.push({ options: this.options }); } }
  const last = () => opened[opened.length - 1].options;
  return { opened, log, load: async () => Razorpay as unknown as RazorpayWindow, close: () => last().modal.ondismiss(), pay: () => last().handler({ ...PROOF, razorpay_subscription_id: 'x' }) };
}

function events(log: string[] = []) {
  return { opening: vi.fn(() => { log.push('cart closed'); }), closed: vi.fn(), paid: vi.fn() } satisfies PayEvents;
}
const clock = (waits: number[] = []) => ({ alive: () => true, sleep: async (seconds: number) => { waits.push(seconds); } });

describe('payments off', () => {
  it('the cart looks as before without a price', () => {
    const html = renderToStaticMarkup(<CartProvider catalogue={cartCatalogue(null, null)}>x</CartProvider>);
    expect(html).toBe('x<dialog aria-label="Cart"><div class="cd"><div class="cd-top"><h2>Your cart</h2><button type="button" class="b b2">Close</button></div><div class="cd-items"><p>Your cart is empty. Add a tool or a piece of equipment.</p></div><p role="status">Prices will show here at launch.</p><button type="button" class="b b1" disabled="">Continue to payment</button></div></dialog>');
  });

  it('is an empty price list for the browser, and another problem is not', async () => {
    const { api, next } = setup({ on: false });
    expect(await api.prices()).toEqual([]);
    next('prices', refusal(500, 'X'));
    expect(await api.prices()).toBeNull();
    expect(await payApi(undefined).prices()).toBeNull();
  });
});

describe('what can be paid for', () => {
  const prices = mapPrices([
    { id: 'posture-tool', billing_period: 'monthly', total_paise: 1 }, { id: 'posture-tool', billing_period: 'yearly', total_paise: 10 },
    { id: 'exercise-library', billing_period: 'monthly', total_paise: 1 }, { id: 'crm', billing_period: 'yearly', total_paise: 10 },
  ]);
  const { items } = cartCatalogue(mapTools(tools), mapEquipment(equipment), prices);
  const some = (...slugs: string[]) => slugs.map((slug) => items.find((item) => item.slug === slug));

  it('leaves equipment and tools without a price in the cart', () => {
    expect(payable(some('posture', 'psychosocial-screening', 'resistance-bands'), prices)).toEqual({ tools: ['posture-tool'], slugs: ['posture'], periods: ['monthly', 'yearly'], equipment: true, unpriced: true });
    expect(payable(some('resistance-bands'), prices)).toMatchObject({ tools: [], periods: [], equipment: true, unpriced: false });
  });

  it('offers only a period in which every tool has a price', () => {
    expect(sharedPeriods(prices, ['posture-tool', 'exercise-library'])).toEqual(['monthly']);
    expect(sharedPeriods(prices, ['posture-tool', 'crm'])).toEqual(['yearly']);
    expect(sharedPeriods(prices, ['exercise-library', 'crm'])).toEqual([]);
  });

  it('drops refused prices, so that the same question is not asked for ever', () => {
    const answer = (code: string, tool?: string) => readAnswer(422, refusal(422, code, tool ? { tools: [tool] } : {}).body);
    expect(pricesWithout(prices, answer('TOOL_PRICE_MISSING', 'posture-tool'), [], 'monthly').filter((row) => row.tool === 'posture-tool').map((row) => row.period)).toEqual(['yearly']);
    expect(pricesWithout(prices, answer('TOOL_NOT_FOR_SALE', 'posture-tool'), [], 'monthly').some((row) => row.tool === 'posture-tool')).toBe(false);
    expect(pricesWithout(prices, answer('TOOL_NOT_FOR_SALE'), ['crm'], 'yearly').some((row) => row.tool === 'crm')).toBe(false);
  });

  it('finds the cart entries of product keys', () => {
    expect(itemsOfTools(['exercise-prescription', 'exercise-library'], items)).toMatchObject({ complete: true, items: [{ slug: 'exercise-library' }] });
    for (const keys of [['exercise-prescription'], ['gone', 'posture-tool'], []]) expect(itemsOfTools(keys, items).complete).toBe(false);
  });
});

describe('the form of a new clinic', () => {
  it('accepts a complete form and sends what the contract asks for', () => {
    expect(checkForm(FORM)).toEqual({});
    const body = formBody({ ...FORM, gstin: ' 07aaaaa0000a1z5 ' });
    expect(body).toEqual({ clinic_name: 'Example Physio', first_name: 'Asha', last_name: 'Rao', email: 'asha@example.com', phone: '9876543210', address: '1 Main Road', city: 'New Delhi', state: 'Delhi', pincode: '110001', gstin: '07AAAAA0000A1Z5' });
    expect(formBody(FORM).gstin).toBeNull();
  });

  it('names every wrong field', () => {
    expect(Object.keys(checkForm(EMPTY_FORM))).toEqual(['clinic_name', 'first_name', 'last_name', 'email', 'email_again', 'phone', 'address', 'city', 'state', 'pincode']);
    for (const [name, value] of [['email', 'asha'], ['email_again', 'other@example.com'], ['phone', '12'], ['state', 'Atlantis'], ['pincode', '011001'], ['gstin', '123']] as const) expect(checkForm({ ...FORM, [name]: value })).toHaveProperty(name);
  });

  it('has the 36 states of the API', () => {
    expect(new Set(STATES).size).toBe(36);
    for (const state of ['Dadra and Nagar Haveli and Daman and Diu', 'Jammu and Kashmir', 'Ladakh', 'Puducherry']) expect(STATES).toContain(state);
  });
});

describe('the answers of the API', () => {
  it('has words for every error code of the contract', () => {
    const codes = ['CART_EMPTY', 'CART_DUPLICATE_TOOL', 'TOOL_NOT_FOR_SALE', 'TOOL_PRICE_MISSING', 'GST_RATES_DIFFER', 'CART_ABOVE_LIMIT', 'CART_NOT_AVAILABLE', 'CHECKOUT_CHOICE_INVALID', 'PRICE_CHANGED', 'NOT_FOUND', 'PAYMENT_RECEIVED', 'PAYMENT_PROVIDER_UNAVAILABLE', 'STATE_INVALID', 'GSTIN_INVALID', 'EMAIL_TAKEN', 'SIGN_UP_NOT_AVAILABLE', 'ALREADY_ACTIVE', 'TOOLS_MISSING', 'CHECKOUT_IN_PROGRESS', 'BILLING_STATE_REQUIRED', 'PAYMENT_NOT_CONFIRMED', 'PAYMENT_UPDATE_NOT_NEEDED', 'CHECKOUT_NOT_READY', 'LOGIN_ALREADY_SET', 'LOGIN_MAIL_LIMIT', 'LOGIN_MAIL_NOT_AVAILABLE', 'PAYMENTS_NOT_AVAILABLE'];
    const words = (status: number, code: string, details = {}) => problemText(readAnswer(status, refusal(status, code, details).body));
    const own: Record<string, string> = { PAYMENTS_NOT_AVAILABLE: 'Online payment is not open yet.', EMAIL_TAKEN: 'This email already has an AV Suite account. Please sign in to buy.', CART_EMPTY: 'Please add at least one tool to your cart.', GST_RATES_DIFFER: 'These tools cannot be paid for together. Please buy them one at a time.' };
    for (const code of codes) expect(words(409, code)).toBe(own[code] ?? `Words of ${code}.`);
    expect(words(429, 'RATE_LIMITED', { retry_after: 61 })).toBe('Too many tries. Please wait 2 minutes and try again.');
    expect(words(500, 'SOMETHING')).toBe('This did not work right now. Please try again in a few minutes.');
    expect(problemText(readAnswer(403, { detail: 'x' }))).toBe('Only the clinic admin can buy.');
    expect(problemText(readAnswer(403, refusal(403, 'WORKSPACE_SUSPENDED').body))).toContain('paused');
    expect(problemText(readAnswer(401, null))).toContain('sign in again');
  });

  it('reads the fields of both kinds of 422', () => {
    expect(readAnswer(422, { detail: [{ loc: ['body', 'phone'], msg: 'x', type: 'y' }, { loc: ['body', 'pincode'] }] }).fields).toEqual(['phone', 'pincode']);
    expect(readAnswer(422, refusal(422, 'GSTIN_INVALID', { field: 'gstin' }).body).fields).toEqual(['gstin']);
  });

  it('uses no quote or checkout that is not complete', () => {
    for (const bad of [null, {}, { tools: [], billing_period: 'monthly', total_paise: 1 }, { tools: [{ id: 'crm' }], billing_period: 'monthly', price_paise: 1, gst_rate: 18, gst_paise: 1, total_paise: 1 }]) expect(readQuote(bad)).toBeNull();
    for (const bad of [null, {}, { checkout_id: 'x', razorpay_subscription_id: 's', razorpay_key_id: 'k' }]) expect(readCheckout(bad)).toBeNull();
  });

  it('asks the API directly as a visitor, and our own route as a clinic', async () => {
    const { api, urls } = setup();
    await api.quote(['posture-tool'], 'monthly');
    await api.newCheckout({ tools: ['posture-tool'], billing_period: 'monthly', expected_total_paise: 118000 });
    await api.mine();
    expect(urls).toEqual([
      { url: 'https://api.example/api/v1/subscriptions/public/quote', credentials: 'omit' },
      { url: 'https://api.example/api/v1/subscriptions/public/checkout', credentials: 'omit' },
      { url: '/api/platform/subscriptions/mine', credentials: 'same-origin' },
    ]);
  });
});

describe('paying', () => {
  it('new clinic: closes the cart, opens Razorpay, reports the payment', async () => {
    const { api, calls } = setup();
    const page = fakeWindow();
    const on = events(page.log);
    expect(await createPayment(api, page.load).pay(newOrder(), on)).toEqual({ kind: 'open' });
    expect(page.log).toEqual(['cart closed', 'window']);
    expect(calls).toEqual([['newCheckout', { tools: ['posture-tool'], billing_period: 'monthly', expected_total_paise: 118000, ...formBody(FORM) }]]);
    expect(page.opened[0].options).toMatchObject({ key: 'rzp_test_fake', subscription_id: 'sub_1', prefill: { email: 'asha@example.com' } });
    page.pay();
    page.close();
    expect(on.paid).toHaveBeenCalledExactlyOnceWith(newOrder(), '00000000-0000-4000-8000-000000000001', PROOF);
    expect(on.closed).not.toHaveBeenCalled();
  });

  it('existing clinic: sends the state only when there is one, and no details', async () => {
    const { api, calls } = setup();
    const page = fakeWindow();
    const payment = createPayment(api, page.load);
    await payment.pay(clinicOrder(), events());
    page.close();
    await payment.pay(clinicOrder({ buyer: { kind: 'clinic', clinicId: 'c1', state: 'Delhi' } }), events());
    const cart = { tools: ['posture-tool'], billing_period: 'monthly', expected_total_paise: 118000 };
    expect(calls).toEqual([['clinicCheckout', cart], ['clinicCheckout', { ...cart, billing_state: 'Delhi' }]]);
    expect(page.opened[0].options.prefill).toBeUndefined();
  });

  it('opens the same checkout again after the window was closed', async () => {
    const { api, called } = setup();
    const page = fakeWindow();
    const on = events();
    const payment = createPayment(api, page.load);
    for (let turn = 0; turn < 3; turn += 1) { await payment.pay(newOrder(), on); page.close(); }
    expect(on.closed).toHaveBeenCalledTimes(3);
    expect(called('newCheckout')).toBe(1);
    expect(page.opened.map(({ options }) => options.subscription_id)).toEqual(['sub_1', 'sub_1', 'sub_1']);
  });

  it('makes a new checkout for another cart, form or clinic, and for one that ends', async () => {
    const { api, called } = setup();
    const page = fakeWindow();
    let now = Date.now();
    const payment = createPayment(api, page.load, () => now);
    const go = async (order: Order) => { await payment.pay(order, events()); page.close(); };
    await go(newOrder());
    await go(newOrder({ buyer: { kind: 'new', form: { ...FORM, city: 'Pune' } } }));
    await go(newOrder({ tools: ['crm'], total: 106200 }));
    expect(called('newCheckout')).toBe(3);
    now += 86_400_000;
    await go(newOrder({ tools: ['crm'], total: 106200 }));
    expect(called('newCheckout')).toBe(4);
    await go(clinicOrder());
    await go(clinicOrder({ buyer: { kind: 'clinic', clinicId: 'c2', state: null } }));
    expect(called('clinicCheckout')).toBe(2);
  });

  it('does not open a window for a checkout that is paid by now', async () => {
    const { api, state } = setup();
    const page = fakeWindow();
    const on = events();
    const payment = createPayment(api, page.load);
    await payment.pay(newOrder(), on);
    page.close();
    for (const entry of state.checkouts.values()) entry.status = 'processing';
    await payment.pay(newOrder(), on);
    expect(page.opened).toHaveLength(1);
    expect(on.paid).toHaveBeenCalledExactlyOnceWith(newOrder(), expect.any(String), null);
  });

  it('cannot start two payments', async () => {
    const { api, called } = setup();
    const page = fakeWindow();
    const payment = createPayment(api, page.load);
    const results = await Promise.all([payment.pay(newOrder(), events()), payment.pay(newOrder(), events())]);
    expect(results.map((result) => result.kind)).toEqual(['open', 'busy']);
    page.pay();
    expect(await payment.pay(newOrder(), events())).toEqual({ kind: 'busy' });
    expect(called('newCheckout')).toBe(1);
    payment.reset();
    expect((await payment.pay(newOrder(), events())).kind).toBe('open');
  });

  it('counts a payment that is reported after the window was closed', async () => {
    const { api } = setup();
    const page = fakeWindow();
    const on = events();
    const payment = createPayment(api, page.load);
    await payment.pay(newOrder(), on);
    page.close();
    page.pay();
    expect(on.paid).toHaveBeenCalledOnce();
    expect((await payment.pay(newOrder(), on)).kind).toBe('busy');
  });

  it('uses no checkout when Razorpay is blocked, and hands on a refusal', async () => {
    const { api, called, next } = setup();
    expect(await createPayment(api, async () => null).pay(newOrder(), events())).toEqual({ kind: 'blocked' });
    expect(called('newCheckout')).toBe(0);
    const page = fakeWindow();
    const payment = createPayment(api, page.load);
    const on = events();
    expect(await payment.pay(newOrder({ total: 100 }), on)).toMatchObject({ kind: 'refused', answer: { code: 'PRICE_CHANGED', details: { quote: { total_paise: 118000 } } } });
    next('newCheckout', refusal(409, 'PAYMENT_RECEIVED'));
    expect(await payment.pay(newOrder(), on)).toMatchObject({ kind: 'refused', answer: { code: 'PAYMENT_RECEIVED' } });
    expect(on.opening).not.toHaveBeenCalled();
    expect(page.opened).toHaveLength(0);
  });
});

describe('the script of Razorpay', () => {
  afterEach(() => { vi.unstubAllGlobals(); });

  it('is loaded once, only on demand, and tried again after it was blocked', async () => {
    const scripts: any[] = [];
    vi.stubGlobal('document', { createElement: () => ({ remove() {} }), head: { append: (script: object) => scripts.push(script) } });
    const both = [loadRazorpay(), loadRazorpay()];
    expect(scripts.map((script) => script.src)).toEqual([RAZORPAY_SCRIPT]);
    scripts[0].onerror();
    expect(await Promise.all(both)).toEqual([null, null]);
    const again = loadRazorpay();
    const Razorpay = class {};
    vi.stubGlobal('Razorpay', Razorpay);
    scripts[1].onload();
    expect(await again).toBe(Razorpay);
    expect(await loadRazorpay()).toBe(Razorpay);
    expect(scripts).toHaveLength(2);
  });
});

describe('after paying', () => {
  async function started(kind: 'new' | 'clinic', over = {}) {
    const context = setup(over);
    const order = kind === 'new' ? newOrder() : clinicOrder();
    const page = fakeWindow();
    await createPayment(context.api, page.load).pay(order, events());
    return { ...context, id: [...context.state.checkouts.keys()][0] as string };
  }

  it('new clinic: confirms once, then asks the status route', async () => {
    const { api, id, next, called } = await started('new');
    next('newConfirm', { status: 0 });
    next('newStatus', refusal(503, 'PAYMENTS_NOT_AVAILABLE'), refusal(429, 'RATE_LIMITED'), { status: 200, body: { data: { status: 'processing', message: 'm' } } }, { status: 200, body: { data: { status: 'ready', message: 'm', login_mail: { email: 'a***@example.com', state: 'sending' } } } }, { status: 200, body: { data: { status: 'ready', message: 'm', login_mail: { email: 'a***@example.com', state: 'sent' } } } });
    const shown: string[] = [];
    expect(await followNewClinic(api, id, PROOF, (status) => shown.push(`${status.status} ${status.mail?.state ?? ''}`), clock())).toBe('settled');
    expect(shown).toEqual(['processing ', 'ready sending', 'ready sent']);
    expect([called('newConfirm'), called('newStatus')]).toEqual([1, 5]);
  });

  it('new clinic: every status, an end, and an unknown checkout', async () => {
    for (const settle of ['ready', 'received', 'closed']) {
      const { api, id } = await started('new', { settle });
      expect(await followNewClinic(api, id, PROOF, () => {}, clock())).toBe('settled');
    }
    const { api, id, called } = await started('new');
    const waits: number[] = [];
    expect(await followNewClinic(api, id, null, () => {}, clock(waits))).toBe('late');
    expect(waits).toEqual(WAITS);
    expect([...waits].sort((a, b) => a - b)).toEqual(waits);
    expect(called('newConfirm')).toBe(0);
    expect(await followNewClinic(api, '00000000-0000-4000-8000-000000000099', null, () => {}, clock())).toBe('unknown');
  });

  it('existing clinic: confirms again, then looks at its subscriptions', async () => {
    const { api, id, next, called, state } = await started('clinic');
    for (let turn = 0; turn < CONFIRMS; turn += 1) next('clinicConfirm', refusal(503, 'X'));
    next('mine', () => { state.mine = [subscription()]; return { status: 200, body: { data: { subscriptions: [subscription({ status: 'payment_due' })] } } }; });
    expect(await followClinic(api, id, PROOF, ['posture-tool'], clock())).toMatchObject({ kind: 'done', status: 'ready' });
    expect([called('clinicConfirm'), called('mine'), called('clinicCheckout')]).toEqual([CONFIRMS, 2, 1]);
  });

  it('existing clinic: ready at once, not confirmed, after a reload, signed out', async () => {
    const first = await started('clinic');
    expect(await followClinic(first.api, first.id, PROOF, ['posture-tool'], clock())).toEqual({ kind: 'done', status: 'ready', message: 'Words of ready.' });

    const second = await started('clinic');
    expect(await followClinic(second.api, second.id, { ...PROOF, razorpay_signature: 'other' }, ['posture-tool'], clock())).toEqual({ kind: 'late' });
    expect(second.called('clinicConfirm')).toBe(1);

    second.state.mine = [subscription()];
    expect(await followClinic(second.api, second.id, null, ['posture-tool'], clock())).toMatchObject({ kind: 'done' });
    expect(await followClinic(second.api, second.id, null, [], clock())).toEqual({ kind: 'late' });

    second.next('clinicConfirm', { status: 401, body: null });
    expect(await followClinic(second.api, second.id, PROOF, ['posture-tool'], clock())).toEqual({ kind: 'signed-out' });
  });

  it('has words for each state of the paid page and never asks to pay again', () => {
    const words = (status: 'waiting' | 'processing' | 'ready' | 'received' | 'closed') => paidWords({ status, message: 'From the API.', mail: null }, null);
    expect(words('ready')[0]).toBe('Your tools are ready');
    expect(words('received')).toEqual(['We received your payment', 'From the API.']);
    expect(words('closed')).toEqual(['This checkout is closed', 'From the API.']);
    for (const [, lead] of [words('waiting'), words('processing'), paidWords(null, 'late'), paidWords(null, 'unknown')]) expect(lead).toContain('do not pay again');
    for (const end of ['late', 'unknown'] as const) expect(paidWords(null, end)[1]).toContain('Contact AV support');
  });
});

describe('my account', () => {
  it('reads each status, without the part of the Exercise Library', () => {
    const rows = subscriptionRows({ subscriptions: ['starting', 'active', 'ending', 'payment_due', 'ended', 'other'].map((status) => subscription({ status })) });
    expect(rows.map((row) => row.status)).toEqual(['starting', 'active', 'ending', 'payment_due', 'ended']);
    expect(subscriptionRow(subscription({ billing_period: 'yearly', tools: [{ id: 'exercise-library', name: 'Exercise Library' }, { id: 'exercise-prescription', name: 'Rx' }] }))).toMatchObject({ names: 'Exercise Library', amount: '₹1,180 incl. GST every year', paidUntil: '24/01/2027', canCancel: true, action: null });
    expect(rows.map(dateNote)).toEqual(['Paid until 24/01/2027', 'Paid until 24/01/2027', 'The paid period ends on 24/01/2027', 'Paid until 24/01/2027', 'Was paid until 24/01/2027']);
    for (const bad of [null, {}, { subscriptions: [null, { id: 'x', status: 'active' }] }]) expect(subscriptionRows(bad)).toEqual([]);
  });

  it('says what a cancel means', () => {
    const words = cancelText(subscriptionRow(subscription()));
    for (const part of ['stops now', 'until at least 24/01/2027', 'cannot be undone', 'buy the tools again later']) expect(words).toContain(part);
    expect(cancelText(subscriptionRow(subscription({ paid_until: null })))).not.toContain('null');
  });

  it('opens only a page of Razorpay', () => {
    for (const url of ['https://rzp.io/i/example', 'https://pages.razorpay.com/x']) expect(paymentLink({ url })).toBe(url);
    for (const url of ['http://rzp.io/i/x', 'https://rzp.io.evil.example/x', 'https://evilrzp.io/x', 'https://a@rzp.io/x', 'https://rzp.io:8443/x', 'javascript:alert(1)', null]) expect(paymentLink({ url })).toBeNull();
  });

  it('reads the invoices and keeps the words of today without them', () => {
    expect(invoiceRows(invoiceList())).toEqual([
      { id: expect.any(String), number: 'AV-0002', note: '01/12/2026, Posture Analysis (monthly), ₹1,180' },
      { id: expect.any(String), number: 'AV-0001', note: '01/11/2026, CRM (monthly), ₹1,062, ₹62 refunded' },
    ]);
    for (const data of [null, {}, { invoices: [] }, { invoices: [{ id: '../x' }] }]) expect(invoiceRows(data)).toEqual([]);
    expect(renderToStaticMarkup(<Invoices mine={readAnswer(503, null)} />)).toBe('<div class="pn"><h2>Invoices</h2><p>Your invoices will show here.</p></div>');
  });
});
