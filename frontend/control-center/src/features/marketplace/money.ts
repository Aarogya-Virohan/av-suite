import { STORE_LIMITS } from '@/lib/platform-api/types';

/*
 * Rupees typed by the operator to whole paise. Text and BigInt only: a price
 * never passes through a floating point number.
 */

/** "1,299.5" -> 129950. Null when it is not an amount with at most two decimals. */
export function rupeesToPaise(text: string): number | null {
  const match = /^(\d{1,3}(?:,\d{2,3})+|\d+)(?:\.(\d{1,2}))?$/.exec(text.trim());
  if (!match) return null;
  const paise = Number(match[1].replace(/,/g, '') + (match[2] ?? '').padEnd(2, '0'));
  return Number.isSafeInteger(paise) ? paise : null;
}

/** 129950 -> "1299.50", for the input. */
export function paiseToRupees(paise: number | null): string {
  if (paise === null) return '';
  const digits = String(paise).padStart(3, '0');
  return `${digits.slice(0, -2)}.${digits.slice(-2)}`;
}

/** "12.5" -> 1250 hundredths of a percent. Null outside 0 to 100 or with more than two decimals. */
export function gstToBasisPoints(text: string): number | null {
  const match = /^(\d{1,3})(?:\.(\d{1,2}))?$/.exec(text.trim());
  if (!match) return null;
  const points = Number(match[1] + (match[2] ?? '').padEnd(2, '0'));
  return points <= 10_000 ? points : null;
}

/** Price with GST in whole paise, half up. */
export function totalWithGst(paise: number, basisPoints: number): number {
  return Number((BigInt(paise) * BigInt(10_000 + basisPoints) + BigInt(5_000)) / BigInt(10_000));
}

export function formatPaise(paise: number): string {
  const [rupees, rest] = paiseToRupees(paise).split('.');
  return `₹${new Intl.NumberFormat('en-IN').format(BigInt(rupees))}.${rest}`;
}

export interface PriceValues {
  price_paise: number | null;
  gst_rate: number | null;
  total_paise: number | null;
}
export type PriceResult = { ok: true; values: PriceValues } | { ok: false; field: 'price_paise' | 'gst_rate'; message: string };

/** The three price values, always together. An empty price is "Price at launch": three nulls. */
export function priceValues(price: string, gst: string): PriceResult {
  if (!price.trim()) return { ok: true, values: { price_paise: null, gst_rate: null, total_paise: null } };
  const paise = rupeesToPaise(price);
  if (paise === null || paise === 0) return { ok: false, field: 'price_paise', message: 'Enter an amount in rupees, for example 1299 or 1299.50.' };
  const points = gstToBasisPoints(gst);
  if (points === null) return { ok: false, field: 'gst_rate', message: 'Enter the GST % from 0 to 100, for example 18.' };
  const total = totalWithGst(paise, points);
  if (total > STORE_LIMITS.paise) return { ok: false, field: 'price_paise', message: 'This price is too high.' };
  return { ok: true, values: { price_paise: paise, gst_rate: points / 100, total_paise: total } };
}
