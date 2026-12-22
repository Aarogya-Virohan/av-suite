// Tool prices from GET /subscriptions/public/plans.
import type { ToolPrice } from './store-types';
import { isRecord, text } from './values';

const toolId = (tool: unknown) => (isRecord(tool) ? text(tool.id) : text(tool));
const PERIODS = ['monthly', 'yearly'];

export function formatPaise(paise: number): string {
  const whole = paise % 100 === 0;
  return `₹${(paise / 100).toLocaleString('en-IN', { minimumFractionDigits: whole ? 0 : 2, maximumFractionDigits: 2 })}`;
}

function planName(period: string, interval: number): string {
  if (interval === 1) return period === 'monthly' ? 'Monthly plan' : 'Yearly plan';
  return `${interval} ${period === 'monthly' ? 'month' : 'year'} plan`;
}

/** The price of the plan that holds exactly this one tool. Monthly comes first. */
export function toolPrice(plans: unknown, productKey: string | null): ToolPrice | null {
  if (!Array.isArray(plans) || !productKey) return null;
  const own = plans.flatMap((plan) => {
    if (!isRecord(plan) || !Array.isArray(plan.tools) || plan.tools.length !== 1 || toolId(plan.tools[0]) !== productKey) return [];
    const { billing_period: period, total_paise: total, billing_interval: interval = 1, currency = 'INR' } = plan;
    if (typeof period !== 'string' || !PERIODS.includes(period) || currency !== 'INR') return [];
    if (!Number.isSafeInteger(total) || (total as number) <= 0 || !Number.isSafeInteger(interval) || (interval as number) < 1) return [];
    return [{ period, total: total as number, interval: interval as number }];
  });
  own.sort((a, b) => PERIODS.indexOf(a.period) - PERIODS.indexOf(b.period) || a.interval - b.interval);
  const best = own[0];
  return best ? { plan: planName(best.period, best.interval), text: `${formatPaise(best.total)} incl. GST` } : null;
}
