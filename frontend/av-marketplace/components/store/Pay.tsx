'use client';

// The inside of the cart: the entries, and with prices also the way to pay.
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useCallback, useEffect, useId, useImperativeHandle, useRef, useState, type FormEvent, type ReactNode, type Ref } from 'react';
import { checkForm, EMPTY_FORM, FIELD_PROBLEM, FIELDS, type BuyerForm, type FormErrors, type FormField } from '../../lib/buyer-form';
import type { CartItem } from '../../lib/cart';
import { itemsOfTools, payable, pricesWithout, toolsOf } from '../../lib/cart-pay';
import { followClinic, pageClock } from '../../lib/follow';
import { payApi, readQuote, type ApiAnswer, type Proof, type Quote } from '../../lib/pay-api';
import { readPending, savePending, type Pending } from '../../lib/pay-store';
import { ADMIN_ONLY, NOT_OPEN, problemText, SIGN_IN_AGAIN, TRY_LATER } from '../../lib/pay-text';
import { createPayment, type Buyer, type Order } from '../../lib/payment';
import { formatPaise, type Period, type PriceRow } from '../../lib/prices';
import { loadRazorpay } from '../../lib/razorpay';
import { STATES } from '../../lib/states';
import { isRecord, text } from '../../lib/values';

const api = payApi(process.env.NEXT_PUBLIC_API_URL);

type Step = 'cart' | 'details' | 'review';
/** A button next to a message. */
type Offer = { kind: 'remove'; slugs: string[] } | { kind: 'add'; items: CartItem[] } | { kind: 'sign-in' | 'account' | 'quote' } | null;
interface Said { text: string; offer: Offer }
const QUIET: Said = { text: '', offer: null };
const PERIOD_WORD = { monthly: 'month', yearly: 'year' };
const TITLE = { cart: 'Your cart', details: 'Your details', review: 'Check and pay' };

export interface PayHandle {
  /** The cart is about to be shown. False while the payment window is open. */
  fresh: () => boolean;
  finished: (checkoutId: string) => void;
}

interface Props {
  ref: Ref<PayHandle>;
  items: CartItem[];
  catalogue: CartItem[];
  empty: boolean;
  prices: PriceRow[];
  setPrices: (prices: PriceRow[]) => void;
  shown: boolean;
  show: () => void;
  hide: () => void;
  remove: (slugs: string[]) => void;
  put: (items: CartItem[]) => void;
  proofOf: (checkoutId: string) => Proof | null;
  finish: (checkoutId: string, paid: boolean) => void;
  onPaid: (pending: Pending, proof: Proof | null) => void;
  onClinicPaid: () => void;
  children: ReactNode;
}

function GoTo({ href }: { href: string }) {
  const router = useRouter();
  useEffect(() => { router.push(href); }, [router, href]);
  return null;
}

function Summary({ quote }: { quote: Quote }) {
  const every = PERIOD_WORD[quote.period];
  return (
    <>
      <dl className="sum">
        {quote.tools.map((tool) => <div key={tool.id}><dt>{tool.name}</dt><dd>{formatPaise(tool.price)}</dd></div>)}
        {quote.discount > 0 && <div><dt>Discount</dt><dd>-{formatPaise(quote.discount)}</dd></div>}
        <div><dt>GST {quote.gstRate}%</dt><dd>{formatPaise(quote.gst)}</dd></div>
        <div className="all"><dt>Total with GST, every {every}</dt><dd>{formatPaise(quote.total)}</dd></div>
      </dl>
      <p>Renews automatically every {every} until you cancel. You can cancel in My account.</p>
    </>
  );
}

function StateSelect({ value, onChange, ...rest }: { value: string; onChange: (value: string) => void } & Record<string, unknown>) {
  return <select value={value} onChange={(event) => onChange(event.target.value)} {...rest}><option value="">Choose a state</option>{STATES.map((state) => <option key={state}>{state}</option>)}</select>;
}

function Field({ field, form, error, onChange }: { field: (typeof FIELDS)[number]; form: BuyerForm; error?: string; onChange: (name: FormField, value: string) => void }) {
  const id = useId();
  const { name, label, hint, max, ...input } = field;
  const about = [hint ? `${id}-hint` : '', error ? `${id}-error` : ''].filter(Boolean).join(' ') || undefined;
  const shared = { id, name, 'aria-invalid': error ? true : undefined, 'aria-describedby': about, 'aria-required': name === 'gstin' ? undefined : true };
  return (
    <div className="fd">
      <label htmlFor={id}>{label}</label>
      {name === 'state'
        ? <StateSelect {...shared} autoComplete={input.autoComplete} value={form.state} onChange={(value) => onChange('state', value)} />
        : <input {...shared} {...input} maxLength={max} value={form[name]} onChange={(event) => onChange(name, event.target.value)} />}
      {hint && <small id={`${id}-hint`}>{hint}</small>}
      {error && <small id={`${id}-error`} className="wrong">{error}</small>}
    </div>
  );
}

export function Pay({ ref, items, catalogue, empty, prices, setPrices, shown, show, hide, remove, put, proofOf, finish, onPaid, onClinicPaid, children }: Props) {
  const [step, setStep] = useState<Step>('cart');
  const [said, setSaid] = useState<Said>(QUIET);
  const [busy, setBusy] = useState(false);
  const [choice, setChoice] = useState<Period>('monthly');
  const [quoted, setQuoted] = useState<{ key: string; quote: Quote } | null>(null);
  const [quoteRound, setQuoteRound] = useState(0);
  const [form, setForm] = useState<BuyerForm>(EMPTY_FORM);
  const [errors, setErrors] = useState<FormErrors>({});
  const [focusError, setFocusError] = useState(0);
  const [clinic, setClinic] = useState<{ id: string; name: string } | null>(null);
  // null = the API did not ask for it.
  const [billingState, setBillingState] = useState<string | null>(null);
  const [stateError, setStateError] = useState('');
  // Razorpay said "paid" and we are not sure yet. While it is set nothing offers to pay.
  const [pending, setPending] = useState<Pending | null>(null);
  const [round, setRound] = useState(0);
  const [waited, setWaited] = useState<'late' | 'signed-out' | null>(null);
  // An earlier payment is already here, or this one is finished.
  const [closed, setClosed] = useState<Said | null>(null);
  const [goPaid, setGoPaid] = useState<string | null>(null);
  const [payment] = useState(() => createPayment(api, loadRazorpay));
  const windowOpen = useRef(false);
  const boughtTools = useRef<string[]>([]);
  const missing = useRef<string[]>([]);
  const body = useRef<HTMLDivElement>(null);
  const title = useRef<HTMLHeadingElement>(null);

  const open = prices.length > 0;
  const cart = payable(items, prices);
  const period = cart.periods.includes(choice) ? choice : cart.periods[0] ?? null;
  const key = period ? `${period}|${cart.tools.join('|')}` : '';
  const quote = quoted?.key === key ? quoted.quote : null;
  const say = (words: string, offer: Offer = null) => setSaid({ text: words, offer });

  useImperativeHandle(ref, () => ({
    fresh() {
      if (windowOpen.current) return false;
      if (!busy) {
        setStep('cart');
        setSaid(QUIET);
      }
      if (waited === 'signed-out') setRound(round + 1);
      return true;
    },
    finished(id) {
      setPending((before) => (before?.id === id ? null : before));
      setGoPaid(null);
      payment.reset();
    },
  }));

  useEffect(() => { setPending(readPending()); }, []);

  // The words of a finished payment stay until they were seen.
  useEffect(() => { if (!shown) setClosed((before) => (before?.offer === null ? null : before)); }, [shown]);

  const goOff = useCallback(() => {
    setPrices([]);
    setStep('cart');
    setSaid({ text: NOT_OPEN, offer: null });
  }, [setPrices]);

  const reloadPrices = useCallback(async (answer: ApiAnswer, tools: string[], forPeriod: Period) => {
    const next = pricesWithout(await api.prices() ?? prices, answer, tools, forPeriod);
    if (!next.length) { goOff(); return; }
    setPrices(next);
    setStep('cart');
    setSaid({ text: `${problemText(answer)} Please check your cart.`, offer: null });
  }, [prices, setPrices, goOff]);

  // The amounts always come from the API. Asked again each time the cart is shown.
  useEffect(() => {
    if (!shown || !period || pending || closed) return;
    let current = true;
    void api.quote(cart.tools, period).then(async (answer) => {
      if (!current) return;
      const next = answer.status === 200 ? readQuote(answer.data) : null;
      if (next) { setQuoted({ key, quote: next }); return; }
      if (answer.code === 'PAYMENTS_NOT_AVAILABLE') { goOff(); return; }
      if (answer.code === 'TOOL_NOT_FOR_SALE' || answer.code === 'TOOL_PRICE_MISSING') { await reloadPrices(answer, cart.tools, period); return; }
      setQuoted(null);
      setSaid({ text: answer.status === 200 ? TRY_LATER : problemText(answer), offer: answer.status === 422 ? null : { kind: 'quote' } });
    });
    return () => { current = false; };
  }, [shown, key, prices, quoteRound, pending === null, closed === null]);

  // A payment of a signed-in clinic is followed here, a new clinic's on its own page.
  useEffect(() => {
    if (pending?.kind !== 'clinic') return;
    let current = true;
    const tools = boughtTools.current.length ? boughtTools.current : pending.slugs.flatMap((slug) => catalogue.find((item) => item.slug === slug)?.tool ?? []);
    setWaited(null);
    void followClinic(api, pending.id, proofOf(pending.id), tools, pageClock(() => current)).then((end) => {
      if (!current) return;
      if (end.kind !== 'done') { setWaited(end.kind); return; }
      finish(pending.id, end.status !== 'closed');
      boughtTools.current = [];
      missing.current = [];
      setStep('cart');
      setClosed({ text: end.message, offer: null });
      onClinicPaid();
    });
    return () => { current = false; };
  }, [pending?.id, round]);

  // A new step starts at its title, a refused form at its first wrong field.
  useEffect(() => { if (step !== 'cart') { title.current?.focus(); body.current?.scrollTo?.(0, 0); } }, [step]);
  useEffect(() => { if (focusError) body.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus(); }, [focusError]);

  async function goOn() {
    if (busy) return;
    setBusy(true);
    setSaid(QUIET);
    const me = await api.me();
    setBusy(false);
    if (me.status === 401) { setClinic(null); setStep('details'); return; }
    const workspace = me.status === 200 && isRecord(me.data) && isRecord(me.data.active_workspace) ? me.data.active_workspace : null;
    const id = workspace && text(workspace.id);
    const name = workspace && text(workspace.name);
    if (!id || !name) say(me.status === 200 ? TRY_LATER : problemText(me));
    else if (workspace.role !== 'admin') say(ADMIN_ONLY);
    else { setClinic({ id, name }); setBillingState(null); setStateError(''); setStep('review'); }
  }

  function showErrors(next: FormErrors) {
    setErrors(next);
    setStep('details');
    setFocusError((count) => count + 1);
  }

  function checkDetails(event: FormEvent) {
    event.preventDefault();
    setSaid(QUIET);
    const wrong = checkForm(form);
    if (Object.keys(wrong).length) showErrors(wrong);
    else { setErrors({}); setStep('review'); }
  }

  async function refused(answer: ApiAnswer, order: Order) {
    const words = problemText(answer);
    const tools = toolsOf(answer);
    const isNew = order.buyer.kind === 'new';
    switch (answer.code) {
      case 'PAYMENTS_NOT_AVAILABLE': goOff(); return;
      case 'TOOL_NOT_FOR_SALE':
      case 'TOOL_PRICE_MISSING': await reloadPrices(answer, order.tools, order.period); return;
      case 'PRICE_CHANGED': {
        const next = readQuote(answer.details.quote);
        if (next) setQuoted({ key, quote: next }); else { setQuoted(null); setQuoteRound((count) => count + 1); }
        say(next ? `The price has changed. The new total is ${formatPaise(next.total)}. Please check it before you pay.` : words);
        return;
      }
      case 'PAYMENT_RECEIVED': setClosed({ text: words, offer: { kind: isNew ? 'sign-in' : 'account' } }); return;
      case 'ALREADY_ACTIVE': {
        if (tools.some((tool) => missing.current.includes(tool.id))) {
          say('One of the added tools is still active. Please cancel the old subscription in My account first, then buy again.', { kind: 'account' });
          return;
        }
        const slugs = items.filter((item) => tools.some((tool) => tool.id === item.tool)).map((item) => item.slug);
        say(tools.length ? `Already active for your clinic: ${tools.map((tool) => tool.name).join(', ')}.` : words, slugs.length ? { kind: 'remove', slugs } : { kind: 'account' });
        return;
      }
      case 'TOOLS_MISSING': {
        const more = itemsOfTools(tools.map((tool) => tool.id), catalogue);
        say(words, more.complete ? { kind: 'add', items: more.items } : { kind: 'account' });
        return;
      }
      case 'BILLING_STATE_REQUIRED':
        setBillingState((before) => before ?? '');
        setStateError('Choose the state of your clinic.');
        setFocusError((count) => count + 1);
        return;
    }
    if (answer.status === 401) { say(`${SIGN_IN_AGAIN} Your cart is saved.`, { kind: 'sign-in' }); return; }
    if (isNew) {
      const wrong = Object.fromEntries(FIELDS.filter(({ name }) => answer.fields.includes(name)).map(({ name }) => [name, answer.code ? words : FIELD_PROBLEM[name]]));
      if (Object.keys(wrong).length) {
        if (answer.code === 'EMAIL_TAKEN') say(words, { kind: 'sign-in' });
        showErrors(wrong);
        return;
      }
    }
    say(words);
  }

  function paid(order: Order, id: string, proof: Proof | null) {
    windowOpen.current = false;
    const next: Pending = { kind: order.buyer.kind, id, slugs: order.slugs };
    savePending(next);
    onPaid(next, proof);
    boughtTools.current = order.tools;
    setBusy(false);
    setSaid(QUIET);
    setStep('cart');
    setPending(next);
    if (next.kind === 'new') { hide(); setGoPaid('/paid'); } else show();
  }

  async function pay() {
    if (busy || !quote || !period) return;
    if (clinic && billingState === '') { setStateError('Choose the state of your clinic.'); setFocusError((count) => count + 1); return; }
    const buyer: Buyer = clinic ? { kind: 'clinic', clinicId: clinic.id, state: billingState } : { kind: 'new', form };
    const order: Order = { buyer, tools: cart.tools, slugs: cart.slugs, period, total: quote.total };
    setBusy(true);
    setSaid(QUIET);
    const result = await payment.pay(order, {
      opening() { windowOpen.current = true; hide(); },
      closed() {
        windowOpen.current = false;
        setBusy(false);
        say('The payment window was closed. Your cart is saved, and you can pay when you are ready.');
        show();
      },
      paid,
    });
    if (result.kind === 'open' || result.kind === 'busy') return;
    windowOpen.current = false;
    setBusy(false);
    show();
    if (result.kind === 'blocked') say('The payment window could not be opened. Please check your connection, or allow checkout.razorpay.com in your browser, and try again. Your cart is saved.');
    if (result.kind === 'refused') await refused(result.answer, order);
  }

  function take(offer: Offer) {
    setSaid(QUIET);
    if (offer?.kind === 'remove') { remove(offer.slugs); if (cart.slugs.every((slug) => offer.slugs.includes(slug))) setStep('cart'); }
    if (offer?.kind === 'add') { missing.current = offer.items.flatMap((item) => item.tool ?? []); put(offer.items); }
    if (offer?.kind === 'quote') setQuoteRound((count) => count + 1);
  }

  const offerButton = (offer: Offer) => {
    switch (offer?.kind) {
      case 'sign-in': return <Link className="b b2" href="/login?back=cart" onClick={hide}>Sign in</Link>;
      case 'account': return <Link className="b b2" href="/account" onClick={hide}>Open My account</Link>;
      case 'remove': return <button type="button" className="b b2" onClick={() => take(offer)}>Remove from the cart</button>;
      case 'add': return <button type="button" className="b b2" onClick={() => take(offer)}>Add {offer.items.map((item) => item.name).join(', ')}</button>;
      case 'quote': return <button type="button" className="b b2" onClick={() => take(offer)}>Try again</button>;
      default: return null;
    }
  };
  const status = <div className="say"><p role="status">{said.text}</p>{offerButton(said.offer)}</div>;
  const top = (words: string) => <div className="cd-top"><h2 ref={title} tabIndex={-1}>{words}</h2><button type="button" className="b b2" onClick={hide}>Close</button></div>;

  if (pending || closed) {
    return (
      <div className="cd cd-pay" ref={body}>
        {top('Your cart')}
        <div className="cd-items">{children}</div>
        {pending ? (
          <div className="say">
            <h3>We are confirming your payment</h3>
            <p role="status">{waited === 'late'
              ? 'This is taking longer than usual. Please do not pay again. Contact AV support and we will help you.'
              : waited === 'signed-out' ? 'Please sign in again to see it. Please do not pay again.' : 'This can take a few minutes. Please do not pay again.'}</p>
            {pending.kind === 'new' && <Link className="b b1" href="/paid" onClick={hide}>See your order</Link>}
            {waited === 'late' && <button type="button" className="b b2" onClick={() => setRound(round + 1)}>Check again</button>}
            {waited === 'signed-out' && offerButton({ kind: 'sign-in' })}
          </div>
        ) : <div className="say"><p role="status">{closed.text}</p>{offerButton(closed.offer ?? { kind: 'account' })}</div>}
        {goPaid && <GoTo href={goPaid} />}
      </div>
    );
  }

  if (!open) {
    return (
      <div className="cd">
        <div className="cd-top"><h2>Your cart</h2><button type="button" className="b b2" onClick={hide}>Close</button></div>
        <div className="cd-items">{children}</div>
        <p role="status">{said.text || 'Prices will show here at launch.'}</p>
        <button type="button" className="b b1" disabled={empty} onClick={() => say(NOT_OPEN)}>Continue to payment</button>
      </div>
    );
  }

  return (
    <div className="cd cd-pay" ref={body}>
      {top(TITLE[step])}
      {step === 'cart' && <>
        <div className="cd-items">{children}</div>
        {cart.equipment && <p>Equipment stays in your cart and is not part of this payment.</p>}
        {cart.unpriced && <p>Tools without a price stay in your cart and are not part of this payment.</p>}
        {cart.periods.length > 1 && (
          <fieldset className="per"><legend>How often would you like to pay?</legend>{cart.periods.map((name) => (
            <label key={name}><input type="radio" name="period" checked={name === period} disabled={busy} onChange={() => { setSaid(QUIET); setChoice(name); }} />{name === 'monthly' ? 'Monthly' : 'Yearly'}</label>
          ))}</fieldset>
        )}
        {cart.tools.length > 0 && !period && <p>These tools are not sold for the same period. Please buy them one at a time.</p>}
        {cart.tools.length === 0 && !empty && <p>Add a tool with a price to pay online.</p>}
        {quote && <Summary quote={quote} />}
        {status}
        <button type="button" className="b b1" disabled={busy || !quote} onClick={() => void goOn()}>{busy ? 'Please wait' : 'Continue to payment'}</button>
      </>}

      {step === 'details' && <>
        <div className="have"><p>Does your clinic already use AV Suite?</p><Link className="b b2" href="/login?back=cart" onClick={hide}>I already have an AV Suite account</Link></div>
        <h3>New to AV Suite</h3>
        <form noValidate onSubmit={checkDetails}>
          {status}
          {FIELDS.map((field) => <Field key={field.name} field={field} form={form} error={errors[field.name]} onChange={(name, value) => { setForm((before) => ({ ...before, [name]: value })); setErrors((before) => ({ ...before, [name]: undefined })); }} />)}
          <button className="b b1">Continue</button>
          <button type="button" className="b b2" onClick={() => { setSaid(QUIET); setStep('cart'); }}>Back to the cart</button>
        </form>
      </>}

      {step === 'review' && <>
        {clinic
          ? <p className="to">You are buying for <b>{clinic.name}</b>.</p>
          : <p className="to">Your sign-in details will be sent to <b>{form.email.trim()}</b>.</p>}
        {clinic && billingState !== null && (
          <div className="fd">
            <label htmlFor="billing-state">State of your clinic</label>
            <StateSelect id="billing-state" aria-invalid={stateError ? true : undefined} aria-describedby={stateError ? 'billing-state-error' : undefined} value={billingState} onChange={(value) => { setBillingState(value); setStateError(''); }} />
            {stateError && <small id="billing-state-error" className="wrong">{stateError}</small>}
          </div>
        )}
        {quote && <Summary quote={quote} />}
        {status}
        <button type="button" className="b b1" disabled={busy || !quote} onClick={() => void pay()}>{busy ? 'Please wait' : quote ? `Pay ${formatPaise(quote.total)}` : 'Pay'}</button>
        <button type="button" className="b b2" disabled={busy} onClick={() => { setSaid(QUIET); setStep(clinic ? 'cart' : 'details'); }}>{clinic ? 'Back to the cart' : 'Change your details'}</button>
      </>}
    </div>
  );
}
