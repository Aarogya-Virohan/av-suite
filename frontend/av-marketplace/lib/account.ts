// What /account shows, built from GET /marketplace/installed and /subscriptions/mine.
import { formatPaise, isAmount } from './prices';
import type { StoreImage, StoreTool } from './store-types';
import { isRecord, isUuid, safeUrl, text } from './values';

export interface AccountTool { key: string; name: string; image: StoreImage | null; note: string }

/** Part of the Exercise Library, so it is not listed on its own. */
const HIDDEN = 'exercise-prescription';

export function formatDate(iso: string): string | null {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? null : date.toLocaleDateString('en-GB', { timeZone: 'Asia/Kolkata' });
}

/** The latest paid_until per tool. */
function paidUntil(mine: unknown): Map<string, string> {
  const dates = new Map<string, string>();
  const list = isRecord(mine) && Array.isArray(mine.subscriptions) ? mine.subscriptions : [];
  for (const row of list) {
    const until = isRecord(row) ? text(row.paid_until) : null;
    if (!until || !isRecord(row) || !Array.isArray(row.tools)) continue;
    for (const tool of row.tools) {
      const key = isRecord(tool) ? text(tool.id) : text(tool);
      if (key && (!dates.has(key) || Date.parse(until) > Date.parse(dates.get(key)))) dates.set(key, until);
    }
  }
  return dates;
}

/** The CRM page that lists every tool of the clinic, or null without an address. */
export function toolsHomeUrl(crmUrl: string | null): string | null {
  const address = safeUrl(crmUrl);
  if (!address) return null;
  const url = new URL(address);
  return `${url.origin}${url.pathname.replace(/\/+$/, '')}/home`;
}

export type SubscriptionStatus = 'starting' | 'active' | 'ending' | 'payment_due' | 'ended';

export interface SubscriptionRow {
  id: string;
  /** Product keys. */
  tools: string[];
  names: string;
  amount: string;
  status: SubscriptionStatus;
  /** Already written as a date. */
  paidUntil: string | null;
  canCancel: boolean;
  action: 'update_payment' | 'buy_again' | null;
}

export const STATUS_TEXT: Record<SubscriptionStatus, string> = {
  starting: 'Starting', active: 'Active', ending: 'Ending', payment_due: 'Payment did not go through', ended: 'Ended',
};

/** One row of GET /subscriptions/mine, also the answer of a cancel. */
export function subscriptionRow(row: unknown): SubscriptionRow | null {
  if (!isRecord(row) || !isUuid(row.id) || typeof row.status !== 'string' || !(row.status in STATUS_TEXT)) return null;
  const tools = (Array.isArray(row.tools) ? row.tools : []).flatMap((tool) => {
    const id = isRecord(tool) ? text(tool.id) : null;
    return id && isRecord(tool) ? [{ id, name: text(tool.name) ?? id }] : [];
  });
  const shown = tools.filter((tool) => tool.id !== HIDDEN);
  const until = text(row.paid_until);
  return {
    id: row.id,
    tools: tools.map((tool) => tool.id),
    names: (shown.length ? shown : tools).map((tool) => tool.name).join(', ') || text(row.plan_name) || 'AV Suite',
    amount: isAmount(row.total_paise) ? `${formatPaise(row.total_paise)} incl. GST every ${row.billing_period === 'yearly' ? 'year' : 'month'}` : '',
    status: row.status as SubscriptionStatus,
    paidUntil: until && formatDate(until),
    canCancel: row.can_cancel === true,
    action: row.payment_action === 'update_payment' || row.payment_action === 'buy_again' ? row.payment_action : null,
  };
}

export const subscriptionRows = (data: unknown): SubscriptionRow[] => (isRecord(data) && Array.isArray(data.subscriptions) ? data.subscriptions : []).flatMap((row) => subscriptionRow(row) ?? []);

/** Razorpay's page to change the payment method, or null for any other address. */
export function paymentLink(data: unknown): string | null {
  const address = isRecord(data) ? safeUrl(data.url) : null;
  if (!address) return null;
  const url = new URL(address);
  return url.protocol === 'https:' && !url.username && !url.port && /(^|\.)(rzp\.io|razorpay\.com)$/.test(url.hostname) ? url.href : null;
}

export interface InvoiceRow { id: string; number: string; note: string }

export function invoiceRows(data: unknown): InvoiceRow[] {
  return (isRecord(data) && Array.isArray(data.invoices) ? data.invoices : []).flatMap((row) => {
    if (!isRecord(row) || !isUuid(row.id)) return [];
    const issued = text(row.issued_at);
    const parts = [issued && formatDate(issued), text(row.description), isAmount(row.total_paise) ? formatPaise(row.total_paise) : null, isAmount(row.refunded_paise) ? `${formatPaise(row.refunded_paise)} refunded` : null];
    return [{ id: row.id, number: text(row.number) ?? 'Invoice', note: parts.filter(Boolean).join(', ') }];
  });
}

export interface Answer { status: number; data: unknown }

export function installedKeys(installed: unknown): string[] {
  return (Array.isArray(installed) ? installed : []).flatMap((row) => (isRecord(row) && row.is_effective === true && text(row.product_key) ? [row.product_key as string] : []));
}

export function accountTools(installed: unknown, mine: Answer, store: StoreTool[]): AccountTool[] {
  const paid = mine.status === 200 ? paidUntil(mine.data) : new Map<string, string>();
  return (Array.isArray(installed) ? installed : []).flatMap((row) => {
    if (!isRecord(row) || row.is_effective !== true) return [];
    const key = text(row.product_key);
    if (!key || key === HIDDEN) return [];
    const shown = store.find((tool) => tool.productKey === key);
    // 403 = payments are on, but only a clinic admin may read the paid date.
    // valid_until can then be 7 days later than the paid date, so no date is shown.
    const until = paid.get(key) ?? (mine.status === 403 ? null : text(row.valid_until));
    const date = until && formatDate(until);
    return [{ key, name: shown?.name ?? text(row.name) ?? key, image: shown?.image ?? null, note: date ? `Paid until ${date}` : 'Active' }];
  });
}
