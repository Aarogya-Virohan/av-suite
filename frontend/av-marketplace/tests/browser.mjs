// The paying pages in a real browser, against tests/fake-api.mjs and a fake Razorpay
// window. Not part of `npm test`, because this app has no browser of its own:
//
//   FAKE_PAY=1 node tests/fake-api.mjs
//   export BACKEND_API_URL=http://localhost:9005 NEXT_PUBLIC_API_URL=http://localhost:9005 NEXT_PUBLIC_CRM_APP_URL=https://crm.example
//   npm run build && npm start
//   PLAYWRIGHT=<folder with node_modules/playwright> node tests/browser.mjs [folder for screenshots]
//
// PLAYWRIGHT defaults to the e2e folder of this repository. BROWSER sets another Chromium.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const { PLAYWRIGHT = fileURLToPath(new URL('../../../e2e', import.meta.url)), SITE = 'http://localhost:3005', API = 'http://localhost:9005', BROWSER, ONLY } = process.env;
const shots = process.argv[2];
const { chromium } = createRequire(`${PLAYWRIGHT}/`)('playwright');
const browser = await chromium.launch(BROWSER ? { executablePath: BROWSER } : {});

const control = (body) => fetch(`${API}/__fake`, { method: body ? 'POST' : 'GET', ...(body ? { body: JSON.stringify(body) } : {}) }).then((answer) => answer.json());
const refuse = (route, status, code, details = {}) => control({ next: [route, status, code, details] });
const PRICES = { monthly: { crm: 90000, 'exercise-library': 150000, 'posture-tool': 100000 }, yearly: { crm: 900000, 'posture-tool': 1000000 } };
const CLEAN = { on: true, prices: PRICES, mine: [], installed: ['posture-tool'], invoices: null, mail: 'sent', settle: 'ready' };
const ID = '00000000-0000-4000-8000-000000000500';
const sub = (over) => ({ id: ID, plan_name: 'x', billing_period: 'monthly', billing_interval: 1, total_paise: 118000, currency: 'INR', tools: [{ id: 'posture-tool', name: 'Posture Analysis' }], status: 'active', paid_until: '2027-01-24T10:00:00+00:00', cancel_at_period_end: false, can_cancel: true, payment_action: null, ...over });

const RAZORPAY = `window.Razorpay = class { constructor(options) { this.options = options; } open() {
  window.rzp = { options: this.options, cartOpen: Boolean(document.querySelector('dialog[open]')), count: (window.rzp?.count ?? 0) + 1 };
} };`;

let failed = 0;
let done = 0;
async function flow(name, run, { width = 1024, height = 860, razorpay = true, cart = [], options = {} } = {}) {
  if (ONLY && !name.includes(ONLY)) return;
  await control({ state: CLEAN });
  const context = await browser.newContext({ viewport: { width, height }, timezoneId: 'Asia/Kolkata', reducedMotion: 'reduce', ...options });
  const page = await context.newPage();
  page.setDefaultTimeout(8000);
  const problems = [];
  page.on('pageerror', (error) => problems.push(String(error)));
  await context.route('https://checkout.razorpay.com/**', (route) => (razorpay ? route.fulfill({ contentType: 'text/javascript', body: RAZORPAY }) : route.abort()));
  await context.route(/rzp\.io|crm\.example/, (route) => route.fulfill({ contentType: 'text/html', body: '<h1>outside</h1>' }));
  await context.addInitScript((slugs) => { if (!localStorage.getItem('av-store-cart')) localStorage.setItem('av-store-cart', JSON.stringify(slugs)); }, cart);
  const before = (await control()).length;
  const since = async (route) => (await control()).slice(before).filter(([called]) => called === route);
  const shot = async (file) => { if (shots) await page.screenshot({ path: `${shots}/${file}-${width}.png` }); };
  try {
    await run({ page, context, since, shot });
    assert.deepEqual(problems, []);
    const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    assert.ok(wide <= 0, `sideways scroll of ${wide}px`);
    done += 1;
    console.log(`ok    ${name}`);
  } catch (error) {
    failed += 1;
    console.log(`FAIL  ${name}\n${error.stack ?? error}`);
    if (shots) await page.screenshot({ path: `${shots}/FAIL-${name.replace(/\W+/g, '-')}.png` });
  }
  await context.close();
}

const cartOf = (page) => page.getByRole('dialog', { name: 'Cart' });
const button = (page, name) => page.getByRole('button', { name, exact: typeof name === 'string' });
const slugsOf = (page) => page.evaluate(() => JSON.parse(localStorage.getItem('av-store-cart')));
const openCart = async (page) => { await page.locator('.cart').click(); await cartOf(page).waitFor(); };
const says = (page, words) => page.getByText(words).first().waitFor();
const FORM = { 'Clinic name': 'Example Physio', 'First name': 'Asha', 'Last name': 'Rao', Email: 'asha@example.com', 'Email once more': 'asha@example.com', 'Mobile number': '98765 43210', 'Clinic address': '1 Main Road', City: 'New Delhi', 'PIN code': '110001' };
async function fill(page) {
  for (const [label, value] of Object.entries(FORM)) await page.getByLabel(label, { exact: true }).fill(value);
  await page.getByLabel('State', { exact: true }).selectOption('Delhi');
}
async function toReview(page, path = '/equipment') {
  await page.goto(SITE + path);
  await openCart(page);
  await says(page, 'Total with GST');
  await button(page, 'Continue to payment').click();
}
const toNewReview = async (page) => { await toReview(page); await fill(page); await button(page, 'Continue').click(); await says(page, 'Your sign-in details will be sent to'); };
const payButton = (page) => button(page, /^Pay ₹/);
const windowOpened = (page, count = 1) => page.waitForFunction((wanted) => window.rzp?.count === wanted, count);
const payNow = (page) => page.evaluate(() => { window.rzp.options.handler({ razorpay_payment_id: 'pay_1', razorpay_signature: 'signed' }); });
const closeWindow = (page) => page.evaluate(() => { window.rzp.options.modal.ondismiss(); });
async function signIn(page, email = 'admin@example.com') {
  await page.locator('main').getByLabel('Email').fill(email);
  await page.locator('main').getByLabel('Password').fill('any');
  await button(page, 'Sign in').click();
}
async function asClinic(page, email) { await page.goto(`${SITE}/login`); await signIn(page, email); await page.waitForURL('**/account'); }

for (const width of [375, 1024, 1440]) {
  await flow(`new clinic buys, ${width}px`, async ({ page, since, shot }) => {
    await page.goto(`${SITE}/equipment`);
    await openCart(page);
    await says(page, 'Total with GST, every month');
    await says(page, 'Equipment stays in your cart and is not part of this payment.');
    await says(page, 'Tools without a price stay in your cart');
    assert.equal(await page.locator('.sum .all dd').innerText(), '₹2,242');
    await shot('cart');
    await page.getByLabel('Yearly').check();
    await says(page, 'Renews automatically every year until you cancel. You can cancel in My account.');
    assert.equal(await page.locator('.sum .all dd').innerText(), '₹22,420');
    await page.getByLabel('Monthly').check();
    await says(page, 'every month until');
    await button(page, 'Continue to payment').click();
    await says(page, 'I already have an AV Suite account');
    await shot('form');
    await button(page, 'Continue').click();
    await says(page, 'Enter the name of your clinic.');
    assert.equal(await page.evaluate(() => document.activeElement.name), 'clinic_name');
    await shot('form-errors');
    await fill(page);
    await page.getByLabel('Email once more').fill('asha@example.con');
    await button(page, 'Continue').click();
    await says(page, 'The two email addresses are not the same.');
    await page.getByLabel('Email once more').fill('asha@example.com');
    await button(page, 'Continue').click();
    await says(page, 'Your sign-in details will be sent to asha@example.com.');
    await shot('check-and-pay');
    assert.equal(await page.locator('script[src*=razorpay]').count(), 0);
    await payButton(page).dblclick();
    await windowOpened(page);
    assert.equal(await page.evaluate(() => window.rzp.cartOpen), false);
    await closeWindow(page);
    await says(page, 'The payment window was closed.');
    await payButton(page).click();
    await windowOpened(page, 2);
    assert.equal((await since('newCheckout')).length, 1);
    await payNow(page);
    await page.waitForURL('**/paid');
    await says(page, 'Your tools are ready');
    await says(page, 'We sent your sign-in details to a***@example.com. Please look in your inbox and spam.');
    await shot('paid');
    assert.deepEqual(await slugsOf(page), ['psychosocial-screening', 'resistance-bands']);
    assert.equal(await page.locator('meta[name=robots]').first().getAttribute('content'), 'noindex, nofollow');
    const kept = await page.evaluate(() => JSON.stringify([{ ...sessionStorage }, { ...localStorage }]));
    for (const secret of ['asha', 'Rao', '98765', 'pay_1', 'signed']) assert.ok(!kept.includes(secret), secret);
    await page.reload();
    await says(page, 'Your tools are ready');
    assert.equal((await since('newConfirm')).length, 1);
  }, { width, height: width === 375 ? 740 : 900, cart: ['posture', 'crm', 'psychosocial-screening', 'resistance-bands'] });
}

await flow('send again after a minute, and its error codes', async ({ page, since }) => {
  await toNewReview(page);
  await page.clock.install();
  await payButton(page).click();
  await windowOpened(page);
  await payNow(page);
  await says(page, 'Check your email');
  assert.equal(await button(page, 'Send again').count(), 0);
  await page.clock.runFor(61_000);
  for (const [status, code, words] of [[503, 'LOGIN_MAIL_NOT_AVAILABLE', 'Words of LOGIN_MAIL_NOT_AVAILABLE.'], [409, 'CHECKOUT_NOT_READY', 'Words of CHECKOUT_NOT_READY.'], [429, 'RATE_LIMITED', 'Too many tries.']]) {
    await refuse('sendLogin', status, code);
    await button(page, 'Send again').click();
    await says(page, words);
  }
  await button(page, 'Send again').click();
  await says(page, 'We sent a new email.');
  assert.equal(await button(page, 'Send again').count(), 0);
  await page.clock.runFor(61_000);
  await refuse('sendLogin', 409, 'LOGIN_MAIL_LIMIT');
  await button(page, 'Send again').click();
  await says(page, 'Words of LOGIN_MAIL_LIMIT.');
  assert.equal(await button(page, 'Send again').count(), 0);
  assert.equal((await since('sendLogin')).length, 5);
  await page.reload();
  await says(page, 'Check your email');
  await page.clock.runFor(61_000);
  await refuse('sendLogin', 409, 'LOGIN_ALREADY_SET');
  await button(page, 'Send again').click();
  await says(page, 'Your sign-in is already set up.');
}, { cart: ['posture'] });

await flow('confirm fails after a payment: keeps asking, never offers to pay', async ({ page, since, shot }) => {
  await control({ state: { settle: 'processing' } });
  await toNewReview(page);
  await page.clock.install();
  await refuse('newConfirm', 503, 'PAYMENTS_NOT_AVAILABLE');
  await payButton(page).click();
  await windowOpened(page);
  await payNow(page);
  await page.waitForURL('**/paid');
  await says(page, 'We are confirming your payment');
  await shot('paid-confirming');
  assert.deepEqual(await slugsOf(page), ['posture']);
  await openCart(page);
  await cartOf(page).getByText('We are confirming your payment').waitFor();
  assert.equal(await button(page, /payment|^Pay/).count(), 0);
  await button(page, 'Close').click();
  await page.reload();
  await says(page, 'We are confirming your payment');
  for (let turn = 0; turn < 16; turn += 1) { await page.clock.runFor(61_000); await page.waitForTimeout(60); }
  await says(page, 'Contact AV support');
  await button(page, 'Check again').click();
  assert.equal((await since('newCheckout')).length, 1);
}, { cart: ['posture'] });

for (const [settle, words] of [['received', 'We received your payment'], ['closed', 'This checkout is closed']]) {
  await flow(`paid page: ${settle}`, async ({ page }) => {
    await control({ state: { settle } });
    await toNewReview(page);
    await payButton(page).click();
    await windowOpened(page);
    await payNow(page);
    await says(page, words);
    assert.deepEqual(await slugsOf(page), settle === 'closed' ? ['posture'] : []);
  }, { cart: ['posture'] });
}

await flow('paid page without a payment', async ({ page }) => { await page.goto(`${SITE}/paid`); await says(page, 'There is no payment to show here.'); });

await flow('refusals of a new clinic', async ({ page, since }) => {
  await toNewReview(page);
  const pay = async (...answer) => { await refuse('newCheckout', ...answer); await payButton(page).click(); };
  await pay(422, 'STATE_INVALID', { field: 'state' });
  await says(page, 'Words of STATE_INVALID.');
  assert.equal(await page.evaluate(() => document.activeElement.name), 'state');
  await button(page, 'Continue').click();
  await pay(422, 'GSTIN_INVALID', { field: 'gstin' });
  await says(page, 'Words of GSTIN_INVALID.');
  assert.equal(await page.evaluate(() => document.activeElement.name), 'gstin');
  await button(page, 'Continue').click();
  await pay(409, 'EMAIL_TAKEN', { field: 'email' });
  await says(page, 'This email already has an AV Suite account.');
  assert.equal(await page.getByRole('link', { name: 'Sign in', exact: true }).count(), 1);
  await button(page, 'Continue').click();
  for (const [status, code] of [[503, 'SIGN_UP_NOT_AVAILABLE'], [502, 'PAYMENT_PROVIDER_UNAVAILABLE'], [422, 'CHECKOUT_CHOICE_INVALID'], [404, 'NOT_FOUND'], [422, 'CART_ABOVE_LIMIT'], [422, 'CART_NOT_AVAILABLE']]) {
    await pay(status, code);
    await says(page, `Words of ${code}.`);
  }
  await pay(429, 'RATE_LIMITED', { retry_after: 100 });
  await says(page, 'Please wait 2 minutes');
  assert.equal(await page.evaluate(() => window.rzp), undefined);
  await pay(409, 'PAYMENT_RECEIVED');
  await says(page, 'Words of PAYMENT_RECEIVED.');
  assert.equal(await button(page, /payment|^Pay/).count(), 0);
  await button(page, 'Close').click();
  await openCart(page);
  assert.equal(await button(page, /payment|^Pay/).count(), 0);
  assert.equal((await since('newCheckout')).length, 11);
}, { cart: ['posture'] });

await flow('the price changes', async ({ page, since }) => {
  await toNewReview(page);
  await control({ state: { prices: { monthly: { 'posture-tool': 200000 }, yearly: {} } } });
  await payButton(page).click();
  await says(page, 'The price has changed. The new total is ₹2,360.');
  assert.equal(await page.evaluate(() => window.rzp), undefined);
  await button(page, 'Pay ₹2,360').click();
  await windowOpened(page);
  assert.deepEqual((await since('newCheckout')).map(([, body]) => body.expected_total_paise), [118000, 236000]);
}, { cart: ['posture'] });

await flow('payments are switched off meanwhile', async ({ page }) => {
  await toNewReview(page);
  await control({ state: { on: false } });
  await payButton(page).click();
  await says(page, 'Online payment is not open yet.');
  await openCartAgain(page);
  assert.deepEqual(await slugsOf(page), ['posture']);
}, { cart: ['posture'] });
async function openCartAgain(page) {
  await button(page, 'Close').click();
  await openCart(page);
  await says(page, 'Prices will show here at launch.');
}

await flow('a tool loses its price', async ({ page }) => {
  await page.goto(`${SITE}/equipment`);
  await control({ state: { prices: { monthly: { crm: 90000 }, yearly: {} } } });
  await openCart(page);
  await says(page, 'Please check your cart.');
  await says(page, 'Total with GST');
  assert.equal(await page.locator('.sum div').first().innerText().then((words) => words.startsWith('CRM')), true);
  assert.equal(await cartOf(page).locator('.rw', { hasText: 'Posture' }).locator('small').innerText(), 'Price at launch');
}, { cart: ['posture', 'crm'] });

await flow('no period in common, and only equipment', async ({ page }) => {
  await control({ state: { prices: PRICES } });
  await page.goto(`${SITE}/equipment`);
  await openCart(page);
  await says(page, 'Add a tool with a price to pay online.');
  assert.equal(await button(page, 'Continue to payment').isDisabled(), true);
}, { cart: ['resistance-bands', 'psychosocial-screening'] });

await flow('Razorpay is blocked', async ({ page, since }) => {
  await toNewReview(page);
  await payButton(page).click();
  await says(page, 'The payment window could not be opened.');
  assert.equal((await since('newCheckout')).length, 0);
  assert.equal(await payButton(page).isEnabled(), true);
}, { razorpay: false, cart: ['posture'] });

await flow('sign in from the cart, then buy as an existing clinic', async ({ page, since, shot }) => {
  await toReview(page);
  await page.getByRole('link', { name: 'I already have an AV Suite account' }).click();
  await page.waitForURL('**/login?back=cart');
  await signIn(page);
  await cartOf(page).waitFor();
  await page.waitForURL(`${SITE}/`);
  await says(page, 'Total with GST');
  await button(page, 'Continue to payment').click();
  await says(page, 'You are buying for Example Physio.');
  await refuse('clinicCheckout', 422, 'BILLING_STATE_REQUIRED', { field: 'billing_state' });
  await payButton(page).click();
  await says(page, 'Choose the state of your clinic.');
  await page.getByLabel('State of your clinic').selectOption('Delhi');
  await shot('existing-clinic');
  await refuse('clinicConfirm', 503, 'X');
  await payButton(page).click();
  await windowOpened(page);
  assert.equal(await page.evaluate(() => window.rzp.cartOpen), false);
  await payNow(page);
  await cartOf(page).getByText('We are confirming your payment').waitFor();
  assert.equal(await button(page, /payment|^Pay/).count(), 0);
  await says(page, 'Words of ready.');
  assert.deepEqual(await slugsOf(page), ['resistance-bands']);
  assert.deepEqual((await since('clinicCheckout')).map(([, body]) => body.billing_state), [undefined, 'Delhi']);
  assert.equal((await since('clinicConfirm')).length, 2);
}, { cart: ['crm', 'resistance-bands'] });

await flow('another way back in the address is not used', async ({ page }) => {
  await page.goto(`${SITE}/login?back=https://evil.example`);
  await signIn(page);
  await page.waitForURL(`${SITE}/account`);
});

await flow('reload while an existing clinic is confirmed', async ({ page, since }) => {
  await asClinic(page);
  await toReview(page);
  await page.clock.install();
  for (let turn = 0; turn < 3; turn += 1) await refuse('clinicConfirm', 503, 'X');
  await payButton(page).click();
  await windowOpened(page);
  await payNow(page);
  await says(page, 'We are confirming your payment');
  await page.reload();
  await openCart(page);
  await says(page, 'We are confirming your payment');
  assert.equal(await button(page, /payment|^Pay/).count(), 0);
  await control({ state: { mine: [sub({ tools: [{ id: 'crm', name: 'CRM' }] })] } });
  await page.clock.runFor(10_000);
  await says(page, 'Payment received. Your tools are ready.');
  assert.deepEqual(await slugsOf(page), []);
  assert.equal((await since('clinicCheckout')).length, 1);
}, { cart: ['crm'] });

await flow('refusals of an existing clinic', async ({ page }) => {
  await asClinic(page);
  await toReview(page);
  const pay = async (...answer) => { await refuse('clinicCheckout', ...answer); await payButton(page).click(); };
  await pay(409, 'CHECKOUT_IN_PROGRESS');
  await says(page, 'Words of CHECKOUT_IN_PROGRESS.');
  await pay(409, 'TOOLS_MISSING', { tools: [{ id: 'exercise-library', name: 'Exercise Library' }, { id: 'exercise-prescription', name: 'Rx' }] });
  await button(page, 'Add Exercise Library').click();
  await page.locator('.sum').getByText('Exercise Library').waitFor();
  await pay(409, 'ALREADY_ACTIVE', { tools: [{ id: 'exercise-library', name: 'Exercise Library' }] });
  await says(page, 'cancel the old subscription in My account first');
  await pay(409, 'ALREADY_ACTIVE', { tools: [{ id: 'posture-tool', name: 'Posture Analysis' }] });
  await says(page, 'Already active for your clinic: Posture Analysis.');
  await button(page, 'Remove from the cart').click();
  assert.deepEqual(await slugsOf(page), ['crm', 'exercise-library']);
  await page.locator('.sum').getByText('CRM').waitFor();
  await pay(401, 'X');
  await says(page, 'Please sign in again. Your cart is saved.');
  await page.getByRole('link', { name: 'Sign in', exact: true }).click();
  await page.waitForURL('**/login?back=cart');
  assert.deepEqual(await slugsOf(page), ['crm', 'exercise-library']);
}, { cart: ['posture', 'crm'] });

await flow('not an admin', async ({ page, since }) => {
  await asClinic(page, 'staff@example.com');
  await toReview(page);
  await says(page, 'Only the clinic admin can buy.');
  assert.equal((await since('clinicCheckout')).length, 0);
}, { cart: ['posture'] });

for (const width of [375, 1440]) {
  await flow(`my account, ${width}px`, async ({ page, since, shot }) => {
    const row = (number, over) => sub({ id: ID.replace('500', String(500 + number)), ...over });
    await control({ state: { installed: ['posture-tool', 'crm'], invoices: { invoices: [{ id: ID, number: 'AV-0001', issued_at: '2026-12-01T10:00:00+05:30', description: 'Posture Analysis (monthly)', total_paise: 118000, currency: 'INR', refunded_paise: 0 }] }, mine: [
      row(0, {}),
      row(1, { status: 'payment_due', payment_action: 'update_payment', tools: [{ id: 'crm', name: 'CRM' }], total_paise: 106200 }),
      row(2, { status: 'payment_due', payment_action: 'buy_again', tools: [{ id: 'crm', name: 'CRM' }, { id: 'exercise-library', name: 'Exercise Library' }, { id: 'exercise-prescription', name: 'Rx' }], total_paise: 283200 }),
      row(3, { status: 'starting', paid_until: null, tools: [{ id: 'psycho-social-screening', name: 'Psychosocial Screening' }] }),
      row(4, { status: 'ended', can_cancel: false, paid_until: '2026-10-24T10:00:00+00:00' }),
    ] } });
    await asClinic(page);
    await says(page, 'AV-0001');
    await page.waitForTimeout(300);
    if (shots) await page.screenshot({ path: `${shots}/account-${width}.png`, fullPage: true });
    const download = page.waitForEvent('download');
    await button(page, 'Download invoice AV-0001').click();
    assert.equal((await download).suggestedFilename(), 'AV-0001.pdf');

    await button(page, 'Cancel Posture Analysis').click();
    await says(page, 'Your tools stay open until at least 24/01/2027.');
    await shot('cancel');
    await refuse('cancel', 502, 'PAYMENT_PROVIDER_UNAVAILABLE');
    await button(page, 'Cancel subscription').click();
    await says(page, 'Please try again.');
    await button(page, 'Cancel subscription').click();
    await says(page, 'the automatic payment is stopped');
    await says(page, 'The paid period ends on 24/01/2027');
    assert.equal((await since('cancel')).length, 2);

    await button(page, 'Buy CRM, Exercise Library again').click();
    await cartOf(page).waitFor();
    assert.deepEqual(await slugsOf(page), ['crm', 'exercise-library']);
    await button(page, 'Close').click();

    await refuse('paymentLink', 409, 'PAYMENT_UPDATE_NOT_NEEDED');
    const lists = (await since('mine')).length;
    await button(page, 'Update payment for CRM').click();
    await says(page, 'Words of PAYMENT_UPDATE_NOT_NEEDED.');
    await page.waitForTimeout(400);
    assert.equal((await since('mine')).length, lists + 1);
    // window.open is not used at all, so a pop-up blocker changes nothing.
    await page.evaluate(() => { window.open = () => null; });
    await button(page, 'Update payment for CRM').click();
    await page.waitForURL('https://rzp.io/i/example');
    await page.goBack();
  }, { width, height: 900 });
}

for (const [name, invoices] of [['missing', null], ['empty', { invoices: [] }]]) {
  await flow(`invoices ${name}`, async ({ page, since }) => {
    await control({ state: { invoices } });
    await asClinic(page);
    await says(page, 'Your invoices will show here.');
    await page.waitForTimeout(400);
    assert.equal((await since('invoices')).length >= 1, true);
    assert.equal(await page.getByText('Your invoices will show here.').count(), 1);
  });
}

await flow('by keyboard', async ({ page }) => {
  await page.goto(`${SITE}/equipment`);
  await page.locator('.cart').focus();
  await page.keyboard.press('Enter');
  await says(page, 'Total with GST');
  await button(page, 'Continue to payment').focus();
  await page.keyboard.press('Enter');
  await says(page, 'New to AV Suite');
  assert.equal(await page.evaluate(() => document.activeElement.textContent), 'Your details');
  await page.keyboard.press('Tab');
  await page.keyboard.press('Tab');
  assert.equal(await page.evaluate(() => document.activeElement.textContent), 'I already have an AV Suite account');
  await page.keyboard.press('Tab');
  assert.equal(await page.evaluate(() => document.activeElement.name), 'clinic_name');
  await page.keyboard.press('Escape');
  assert.equal(await cartOf(page).count(), 0);
}, { cart: ['posture'] });

await browser.close();
console.log(`${done} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
