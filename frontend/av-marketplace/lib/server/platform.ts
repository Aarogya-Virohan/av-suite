// What /api/platform passes on to the API for the signed-in clinic. Every entry
// is one exact method and path. It must never become an open proxy.
import { isAmount, isPeriod } from '../prices';
import { isRecord, isUuid, type Json } from '../values';

export interface PlatformRoute {
  /** The API path. It is built here and never copied from the request. */
  path: string;
  /** A 401 means that the sign-in has ended. */
  endsSession?: boolean;
  timeoutMs: number;
  file?: boolean;
  /** Returns the body to send, or null when its shape is wrong. Without it nothing is sent. */
  body?: (value: unknown) => Json | null;
}

/** The API asks Razorpay in these calls. Stays under maxDuration of the route. */
const SLOW_MS = 55_000;
const RAZORPAY_READ_MS = 30_000;
const READ_MS = 8000;

const shortText = (value: unknown, max: number): value is string => typeof value === 'string' && value.trim() !== '' && value.length <= max;

export function checkoutBody(value: unknown): Json | null {
  if (!isRecord(value)) return null;
  const { tools, billing_period, expected_total_paise, billing_state } = value;
  if (!Array.isArray(tools) || !tools.length || tools.length > 20 || !tools.every((tool) => typeof tool === 'string' && /^[a-z0-9-]{1,64}$/.test(tool))) return null;
  if (!isPeriod(billing_period) || !isAmount(expected_total_paise)) return null;
  if (billing_state !== undefined && !shortText(billing_state, 120)) return null;
  return { tools, billing_period, expected_total_paise, ...(billing_state === undefined ? {} : { billing_state }) };
}

export function proofBody(value: unknown): Json | null {
  if (!isRecord(value)) return null;
  const { razorpay_payment_id, razorpay_signature } = value;
  return shortText(razorpay_payment_id, 64) && shortText(razorpay_signature, 128) ? { razorpay_payment_id, razorpay_signature } : null;
}

/** null = not on the list. */
export function platformRoute(method: 'GET' | 'POST', segments: string[]): PlatformRoute | null {
  const path = segments.join('/');
  if (method === 'GET') {
    // subscriptions/mine can answer 401 while it does not exist yet: that must not sign anyone out.
    if (path === 'me' || path === 'marketplace/installed') return { path, endsSession: true, timeoutMs: READ_MS };
    if (path === 'subscriptions/mine' || path === 'subscriptions/invoices') return { path, timeoutMs: READ_MS };
  }
  const [area, second, third, fourth] = segments;
  if (area !== 'subscriptions') return null;
  if (method === 'GET') {
    if (segments.length === 3 && isUuid(second) && third === 'payment-link') return { path: `subscriptions/${second}/payment-link`, timeoutMs: RAZORPAY_READ_MS };
    if (segments.length === 4 && second === 'invoices' && isUuid(third) && fourth === 'pdf') return { path: `subscriptions/invoices/${third}/pdf`, timeoutMs: RAZORPAY_READ_MS, file: true };
    return null;
  }
  if (path === 'subscriptions/checkout') return { path, timeoutMs: SLOW_MS, body: checkoutBody };
  if (segments.length === 4 && second === 'checkout' && isUuid(third) && fourth === 'confirm') return { path: `subscriptions/checkout/${third}/confirm`, timeoutMs: SLOW_MS, body: proofBody };
  if (segments.length === 3 && isUuid(second) && third === 'cancel') return { path: `subscriptions/${second}/cancel`, timeoutMs: SLOW_MS };
  return null;
}
