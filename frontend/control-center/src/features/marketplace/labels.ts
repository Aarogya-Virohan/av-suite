import type { BadgeTone } from '@/components/ui/brand';
import type { SiteItemKind, StockState, ToolGroup, ToolState } from '@/lib/platform-api/types';

export const TOOL_STATE_LABEL: Record<ToolState, string> = { live: 'Live', coming_soon: 'Coming soon', hidden: 'Hidden' };
export const TOOL_STATE_TONE: Record<ToolState, BadgeTone> = { live: 'ok', coming_soon: 'info', hidden: 'neutral' };
export const TOOL_GROUP_LABEL: Record<ToolGroup, string> = { clinical: 'Clinical', management: 'Management' };
export const STOCK_LABEL: Record<StockState, string> = { in_stock: 'In stock', made_to_order: 'Made to order', out_of_stock: 'Out of stock' };
export const SITE_ITEM_LABEL: Record<SiteItemKind, string> = { website: 'Website link', banner: 'Offer banner' };

export function countryName(code: string | null): string {
  if (!code) return '-';
  try {
    return new Intl.DisplayNames(['en'], { type: 'region' }).of(code) ?? code;
  } catch {
    return code;
  }
}
