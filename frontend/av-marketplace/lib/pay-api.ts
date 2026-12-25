// The calls of docs/marketplace/SUBSCRIPTIONS_API.md. A new buyer's browser asks
// the API directly, because its limits count per visitor. Calls of a signed-in
// clinic go through our own route, which adds the httpOnly cookie.
import { isAmount, isPeriod, mapPrices, type Period, type PriceRow } from './prices';
import { errorCode, isRecord, isUuid, text, type Json } from './values';

export interface ApiAnswer {
  /** 0 = there was no answer. */
  status: number;
  data: unknown;
  code: string | null;
  /** Words of the API that may be shown. */
  message: string | null;
  details: Json;
  /** Names of the fields a 422 is about. */
  fields: string[];
}

export interface Quote {
  tools: { id: string; name: string; price: number }[];
  period: Period;
  price: number;
  discount: number;
  gstRate: number;
  gst: number;
  total: number;
}

export interface Checkout { id: string; subscriptionId: string; keyId: string; planName: string; expiresAt: number }
export interface Proof { razorpay_payment_id: string; razorpay_signature: string }

export type PayStatus = 'waiting' | 'processing' | 'ready' | 'received' | 'closed';
export type MailState = 'sent' | 'sending' | 'not_sent' | 'done';
export interface LoginMail { email: string; state: MailState }
export interface StatusAnswer { status: PayStatus; message: string; mail: LoginMail | null }

const NO_ANSWER: ApiAnswer = { status: 0, data: null, code: null, message: null, details: {}, fields: [] };

export function readAnswer(status: number, payload: unknown): ApiAnswer {
  if (!isRecord(payload)) return { ...NO_ANSWER, status };
  const error = isRecord(payload.meta) && isRecord(payload.meta.error) ? payload.meta.error : isRecord(payload.detail) ? payload.detail : {};
  const fields = (Array.isArray(payload.detail) ? payload.detail : []).flatMap((row) => {
    const name = isRecord(row) && Array.isArray(row.loc) ? text(row.loc[1]) : null;
    return name ? [name] : [];
  });
  const details = isRecord(error.details) ? error.details : {};
  const field = text(details.field);
  return { status, data: payload.data ?? null, code: errorCode(payload), message: text(error.message), details, fields: field ? [field, ...fields] : fields };
}

export function readQuote(value: unknown): Quote | null {
  if (!isRecord(value) || !Array.isArray(value.tools) || !isPeriod(value.billing_period) || !isAmount(value.total_paise)) return null;
  const tools = value.tools.flatMap((row) => {
    const id = isRecord(row) ? text(row.id) : null;
    return isRecord(row) && id && isAmount(row.price_paise) ? [{ id, name: text(row.name) ?? id, price: row.price_paise }] : [];
  });
  const { price_paise: price, discount_paise: discount = 0, gst_rate: gstRate, gst_paise: gst } = value;
  if (!tools.length || tools.length !== value.tools.length || !isAmount(price) || typeof discount !== 'number' || typeof gstRate !== 'number' || typeof gst !== 'number') return null;
  return { tools, period: value.billing_period, price, discount, gstRate, gst, total: value.total_paise };
}

export function readCheckout(value: unknown): Checkout | null {
  if (!isRecord(value)) return null;
  const { checkout_id: id, razorpay_subscription_id, razorpay_key_id, plan_name, expires_at } = value;
  const subscriptionId = text(razorpay_subscription_id);
  const keyId = text(razorpay_key_id);
  const expiresAt = Date.parse(text(expires_at) ?? '');
  // Without a usable end it is used once and never opened again.
  return isUuid(id) && subscriptionId && keyId ? { id, subscriptionId, keyId, planName: text(plan_name) ?? 'AV Suite', expiresAt: Number.isNaN(expiresAt) ? 0 : expiresAt } : null;
}

const STATUSES: PayStatus[] = ['waiting', 'processing', 'ready', 'received', 'closed'];
const MAIL_STATES: MailState[] = ['sent', 'sending', 'not_sent', 'done'];

export function readMail(data: unknown): LoginMail | null {
  const mail = isRecord(data) && isRecord(data.login_mail) ? data.login_mail : null;
  return mail && MAIL_STATES.includes(mail.state as MailState) ? { email: text(mail.email) ?? '', state: mail.state as MailState } : null;
}

export function readStatus(answer: ApiAnswer): StatusAnswer | null {
  if (answer.status !== 200 || !isRecord(answer.data) || !STATUSES.includes(answer.data.status as PayStatus)) return null;
  return { status: answer.data.status as PayStatus, message: text(answer.data.message) ?? '', mail: readMail(answer.data) };
}

export type PayApi = ReturnType<typeof payApi>;

export function payApi(apiUrl: string | undefined, send: typeof fetch = (url, init) => fetch(url, init)) {
  async function call(url: string, method: 'GET' | 'POST', credentials: RequestCredentials, body?: object): Promise<ApiAnswer> {
    try {
      const response = await send(url, {
        method,
        headers: { Accept: 'application/json', ...(body ? { 'Content-Type': 'application/json' } : {}) },
        ...(body ? { body: JSON.stringify(body) } : {}),
        credentials,
        cache: 'no-store',
      });
      return readAnswer(response.status, await response.json().catch(() => null));
    } catch {
      return NO_ANSWER;
    }
  }
  const open = async (path: string, method: 'GET' | 'POST' = 'GET', body?: object) => (
    apiUrl ? call(`${apiUrl.replace(/\/+$/, '')}/api/v1/subscriptions/public/${path}`, method, 'omit', body) : NO_ANSWER
  );
  const own = (path: string, method: 'GET' | 'POST' = 'GET', body?: object) => call(`/api/platform/${path}`, method, 'same-origin', body);
  return {
    /** null = the list could not be loaded. Empty = online payment is off. */
    async prices(): Promise<PriceRow[] | null> {
      const answer = await open('tool-prices');
      if (answer.code === 'PAYMENTS_NOT_AVAILABLE') return [];
      return answer.status === 200 ? mapPrices(answer.data) : null;
    },
    quote: (tools: string[], period: Period) => open('quote', 'POST', { tools, billing_period: period }),
    newCheckout: (body: object) => open('checkout', 'POST', body),
    newConfirm: (id: string, proof: Proof) => open(`checkout/${id}/confirm`, 'POST', proof),
    newStatus: (id: string) => open(`checkout/${id}`),
    sendLogin: (id: string) => open(`checkout/${id}/send-login`, 'POST'),
    me: () => own('me'),
    installed: () => own('marketplace/installed'),
    mine: () => own('subscriptions/mine'),
    invoices: () => own('subscriptions/invoices'),
    clinicCheckout: (body: object) => own('subscriptions/checkout', 'POST', body),
    clinicConfirm: (id: string, proof: Proof) => own(`subscriptions/checkout/${id}/confirm`, 'POST', proof),
    cancel: (id: string) => own(`subscriptions/${id}/cancel`, 'POST'),
    paymentLink: (id: string) => own(`subscriptions/${id}/payment-link`),
  };
}
