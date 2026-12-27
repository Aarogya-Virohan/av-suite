// Razorpay Checkout, loaded only when somebody pays.
import type { Checkout, Proof } from './pay-api';
import { isRecord, text } from './values';

export const RAZORPAY_SCRIPT = 'https://checkout.razorpay.com/v1/checkout.js';
const LOAD_MS = 20_000;

export type RazorpayWindow = new (options: object) => { open: () => void };

const present = () => (globalThis as { Razorpay?: RazorpayWindow }).Razorpay ?? null;
let loading: Promise<RazorpayWindow | null> | null = null;

/** null = blocked or offline. The next call tries again. */
export function loadRazorpay(): Promise<RazorpayWindow | null> {
  const ready = present();
  if (ready) return Promise.resolve(ready);
  loading ??= new Promise<RazorpayWindow | null>((resolve) => {
    const script = document.createElement('script');
    const finish = () => {
      clearTimeout(timer);
      loading = null;
      const found = present();
      if (!found) script.remove();
      resolve(found);
    };
    const timer = setTimeout(finish, LOAD_MS);
    script.src = RAZORPAY_SCRIPT;
    script.async = true;
    script.onload = finish;
    script.onerror = finish;
    document.head.append(script);
  });
  return loading;
}

export interface Prefill { name: string; email: string; contact: string }

export function razorpayOptions(checkout: Checkout, prefill: Prefill | null, onPaid: (proof: Proof) => void, onClosed: () => void) {
  return {
    key: checkout.keyId,
    subscription_id: checkout.subscriptionId,
    name: 'Aarogya Virohan',
    description: checkout.planName,
    ...(prefill ? { prefill } : {}),
    theme: { color: '#0b6b66' },
    modal: { ondismiss: onClosed, confirm_close: true },
    handler: (answer: unknown) => {
      const row = isRecord(answer) ? answer : {};
      // Razorpay calls this only after a payment. Confirm decides, whatever is in it.
      onPaid({ razorpay_payment_id: text(row.razorpay_payment_id) ?? '', razorpay_signature: text(row.razorpay_signature) ?? '' });
    },
  };
}
