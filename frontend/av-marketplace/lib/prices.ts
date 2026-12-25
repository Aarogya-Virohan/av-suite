// Tool prices from GET /subscriptions/public/tool-prices.
import type { ToolPrice } from './store-types';
import { isRecord, text } from './values';

export type Period = 'monthly' | 'yearly';
/** The order in which periods are offered. */
export const PERIODS: Period[] = ['monthly', 'yearly'];

/** What one tool costs for one period. */
export interface PriceRow { tool: string; period: Period; total: number }

export const isPeriod = (value: unknown): value is Period => PERIODS.includes(value as Period);
export const isAmount = (value: unknown): value is number => Number.isSafeInteger(value) && (value as number) > 0;

export function formatPaise(paise: number): string {
  const whole = paise % 100 === 0;
  return `₹${(paise / 100).toLocaleString('en-IN', { minimumFractionDigits: whole ? 0 : 2, maximumFractionDigits: 2 })}`;
}

export const planName = (period: Period): string => (period === 'monthly' ? 'Monthly plan' : 'Yearly plan');

/** The price list. An empty list = online payment is not open. */
export function mapPrices(data: unknown): PriceRow[] {
  return (Array.isArray(data) ? data : []).flatMap((row) => {
    if (!isRecord(row)) return [];
    const { billing_period: period, total_paise: total, billing_interval: interval = 1, currency = 'INR' } = row;
    const tool = text(row.id);
    return tool && isPeriod(period) && isAmount(total) && interval === 1 && currency === 'INR' ? [{ tool, period, total }] : [];
  });
}

/** The price shown with a tool. Monthly comes first. */
export function toolPrice(prices: PriceRow[], productKey: string | null): ToolPrice | null {
  const own = prices.filter((row) => row.tool === productKey);
  const best = own.find((row) => row.period === 'monthly') ?? own[0];
  return best ? { plan: planName(best.period), text: `${formatPaise(best.total)} incl. GST` } : null;
}

/** The periods in which every one of these tools has a price. */
export function sharedPeriods(prices: PriceRow[], tools: string[]): Period[] {
  if (!tools.length) return [];
  return PERIODS.filter((period) => tools.every((tool) => prices.some((row) => row.tool === tool && row.period === period)));
}
