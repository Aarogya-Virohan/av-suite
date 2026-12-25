// One payment at a time: from the pay button to Razorpay's answer.
import { formBody, type BuyerForm } from './buyer-form';
import { readCheckout, type ApiAnswer, type Checkout, type PayApi, type Proof, readStatus } from './pay-api';
import type { Period } from './prices';
import { razorpayOptions, type RazorpayWindow } from './razorpay';

export type Buyer = { kind: 'new'; form: BuyerForm } | { kind: 'clinic'; clinicId: string; state: string | null };

export interface Order {
  buyer: Buyer;
  /** Product keys, as in the quote. */
  tools: string[];
  /** The same tools as cart entries. */
  slugs: string[];
  period: Period;
  /** The total the buyer saw, in paise. */
  total: number;
}

export type PayResult =
  /** The window is open, or a payment is already on its way. */
  | { kind: 'open' | 'busy' }
  /** Razorpay could not be loaded or opened. */
  | { kind: 'blocked' }
  | { kind: 'refused'; answer: ApiAnswer };

export interface PayEvents {
  /** Called before Razorpay opens: an open <dialog> would block its window. */
  opening: () => void;
  closed: () => void;
  /** Razorpay says it is paid. From here on nothing may offer to pay again. */
  paid: (order: Order, checkoutId: string, proof: Proof | null) => void;
}

/** A checkout is not opened again when it ends within this time. */
const EXPIRY_MARGIN_MS = 5 * 60_000;

function orderBody({ buyer, tools, period, total }: Order): object {
  const cart = { tools, billing_period: period, expected_total_paise: total };
  if (buyer.kind === 'new') return { ...cart, ...formBody(buyer.form) };
  return buyer.state ? { ...cart, billing_state: buyer.state } : cart;
}

export function createPayment(api: PayApi, load: () => Promise<RazorpayWindow | null>, now: () => number = Date.now) {
  let busy = false;
  let saved: { key: string; checkout: Checkout } | null = null;

  /** The checkout of the same cart and form, or a new one. */
  async function checkoutOf(order: Order, key: string): Promise<{ checkout: Checkout } | { answer: ApiAnswer } | { paidId: string }> {
    if (saved?.key === key && saved.checkout.expiresAt - EXPIRY_MARGIN_MS > now()) {
      const { checkout } = saved;
      if (order.buyer.kind === 'clinic') return { checkout };
      // The payment may have gone through although the window was closed.
      const status = readStatus(await api.newStatus(checkout.id))?.status ?? 'waiting';
      if (status === 'waiting') return { checkout };
      if (status !== 'closed') return { paidId: checkout.id };
    }
    saved = null;
    const answer = await (order.buyer.kind === 'new' ? api.newCheckout : api.clinicCheckout)(orderBody(order));
    const checkout = answer.status === 201 || answer.status === 200 ? readCheckout(answer.data) : null;
    if (!checkout) return { answer };
    saved = { key, checkout };
    return { checkout };
  }

  async function start(order: Order, events: PayEvents): Promise<PayResult> {
    // First the script: a blocked one must not use up a checkout.
    const Razorpay = await load();
    if (!Razorpay) return { kind: 'blocked' };
    const found = await checkoutOf(order, JSON.stringify([order.buyer.kind === 'clinic' ? order.buyer.clinicId : null, orderBody(order)]));
    if ('answer' in found) return { kind: 'refused', answer: found.answer };
    if ('paidId' in found) {
      events.paid(order, found.paidId, null);
      return { kind: 'open' };
    }

    const { checkout } = found;
    let paid = false;
    let closed = false;
    const onPaid = (proof: Proof) => {
      if (paid) return;
      paid = true;
      busy = true;
      events.paid(order, checkout.id, proof);
    };
    const onClosed = () => {
      if (paid || closed) return;
      closed = true;
      busy = false;
      events.closed();
    };
    const prefill = order.buyer.kind === 'new' ? { name: `${order.buyer.form.first_name.trim()} ${order.buyer.form.last_name.trim()}`, email: order.buyer.form.email.trim(), contact: order.buyer.form.phone.trim() } : null;
    try {
      const view = new Razorpay(razorpayOptions(checkout, prefill, onPaid, onClosed));
      events.opening();
      view.open();
    } catch {
      return { kind: 'blocked' };
    }
    return { kind: 'open' };
  }

  return {
    async pay(order: Order, events: PayEvents): Promise<PayResult> {
      if (busy) return { kind: 'busy' };
      busy = true;
      let result: PayResult = { kind: 'blocked' };
      try {
        result = await start(order, events);
      } finally {
        if (result.kind !== 'open') busy = false;
      }
      return result;
    },
    /** After a finished payment the next one may start. */
    reset() {
      busy = false;
      saved = null;
    },
  };
}
