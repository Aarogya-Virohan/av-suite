import type { StoreImage, StoreProduct, StoreTool } from './store-types';

export interface CartItem { slug: string; name: string; image: StoreImage | null; note: string }

export interface CartCatalogue {
  items: CartItem[];
  /** False while a list could not be loaded: then nothing is dropped from a cart. */
  complete: boolean;
}

export const toolCartItem = (tool: StoreTool): CartItem => ({ slug: tool.slug, name: tool.name, image: tool.image, note: tool.price?.plan ?? 'Monthly plan' });
export const productCartItem = (product: StoreProduct): CartItem => ({ slug: product.slug, name: product.name, image: product.image, note: 'One item' });

/** null = the list could not be loaded. */
export function cartCatalogue(tools: StoreTool[] | null, products: StoreProduct[] | null): CartCatalogue {
  const items = [...(tools ?? []).filter((tool) => !tool.comingSoon).map(toolCartItem), ...(products ?? []).map(productCartItem)];
  // Two empty lists are not a reason to empty somebody's cart.
  return { items, complete: tools !== null && products !== null && items.length > 0 };
}

/** The saved cart, without unknown and coming-soon entries once the lists are known. */
export function restoreCart(saved: string | null, catalogue: CartCatalogue): string[] {
  let value: unknown;
  try { value = JSON.parse(saved ?? '[]'); } catch { return []; }
  if (!Array.isArray(value)) return [];
  const slugs = [...new Set(value.filter((slug): slug is string => typeof slug === 'string'))];
  return catalogue.complete ? slugs.filter((slug) => catalogue.items.some((item) => item.slug === slug)) : slugs;
}
