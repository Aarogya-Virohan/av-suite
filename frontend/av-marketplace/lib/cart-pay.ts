// Which part of a cart can be paid for, and what to offer when a checkout is refused.
import type { CartItem } from './cart';
import type { ApiAnswer } from './pay-api';
import { sharedPeriods, type Period, type PriceRow } from './prices';
import { isRecord, text } from './values';

export interface Payable {
  /** Product keys, sorted, so that the same cart always looks the same. */
  tools: string[];
  slugs: string[];
  periods: Period[];
  /** Things that stay in the cart and are not paid for here. */
  equipment: boolean;
  unpriced: boolean;
}

export const hasPrice = (item: CartItem, prices: PriceRow[]) => item.tool !== null && prices.some((row) => row.tool === item.tool);

export function payable(items: CartItem[], prices: PriceRow[]): Payable {
  const priced = items.filter((item) => hasPrice(item, prices));
  const tools = [...new Set(priced.map((item) => item.tool))].sort();
  const rest = items.filter((item) => !priced.includes(item));
  return {
    tools,
    slugs: priced.map((item) => item.slug),
    periods: sharedPeriods(prices, tools),
    equipment: rest.some((item) => item.kind === 'equipment'),
    unpriced: rest.some((item) => item.kind === 'tool'),
  };
}

export const toolsOf = ({ details }: ApiAnswer): { id: string; name: string }[] => (Array.isArray(details.tools) ? details.tools : []).flatMap((tool) => {
  const id = isRecord(tool) ? text(tool.id) : text(tool);
  return id ? [{ id, name: (isRecord(tool) && text(tool.name)) || id }] : [];
});

/** The price list after TOOL_NOT_FOR_SALE or TOOL_PRICE_MISSING: the refused tools are gone even if the fresh list still has them. */
export function pricesWithout(prices: PriceRow[], answer: ApiAnswer, tools: string[], period: Period): PriceRow[] {
  const named = toolsOf(answer).map((tool) => tool.id);
  const refused = named.length ? named : tools;
  return prices.filter((row) => !refused.includes(row.tool) || (answer.code !== 'TOOL_NOT_FOR_SALE' && row.period !== period));
}

/** A part of the Exercise Library, never sold on its own. */
const LIBRARY_PART = 'exercise-prescription';

/** The cart entries of these product keys. `complete` = every one of them can be added. */
export function itemsOfTools(tools: string[], catalogue: CartItem[]): { items: CartItem[]; complete: boolean } {
  const sold = tools.filter((tool) => tool !== LIBRARY_PART);
  const items = sold.flatMap((tool) => catalogue.find((item) => item.tool === tool) ?? []);
  return { items, complete: items.length > 0 && items.length === sold.length };
}
