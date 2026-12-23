// What /account shows, built from GET /marketplace/installed and /subscriptions/mine.
import type { StoreImage, StoreTool } from './store-types';
import { isRecord, safeUrl, text } from './values';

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
