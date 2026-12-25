// What survives a reload while a payment is being confirmed: the checkout id in
// sessionStorage, and next to the saved cart which entries it pays for. Never form data.
import { isRecord, isUuid } from './values';

export type PendingKind = 'new' | 'clinic';
export interface Pending { kind: PendingKind; id: string; slugs: string[] }

const ID_KEY = { new: 'av-store-checkout', clinic: 'av-store-clinic-checkout' } as const;
const SLUGS_KEY = 'av-store-cart-paid';

// Storage can be blocked. Then it lasts for this visit only.
const memory = new Map<string, string>();

function put(area: () => Storage, key: string, value: string | null) {
  if (value === null) memory.delete(key); else memory.set(key, value);
  try { if (value === null) area().removeItem(key); else area().setItem(key, value); } catch { /* see memory */ }
}
function get(area: () => Storage, key: string): string | null {
  try { return area().getItem(key) ?? memory.get(key) ?? null; } catch { return memory.get(key) ?? null; }
}
const session = () => sessionStorage;
const local = () => localStorage;

export function savePending({ kind, id, slugs }: Pending) {
  put(session, ID_KEY[kind], id);
  put(local, SLUGS_KEY, JSON.stringify({ id, slugs }));
}

/** The checkout the paid page is about, also after it is finished. */
export function paidCheckoutId(): string | null {
  const id = get(session, ID_KEY.new);
  return isUuid(id) ? id : null;
}

function paidSlugs(id: string): string[] | null {
  try {
    const value: unknown = JSON.parse(get(local, SLUGS_KEY) ?? 'null');
    return isRecord(value) && value.id === id && Array.isArray(value.slugs) ? value.slugs.filter((slug): slug is string => typeof slug === 'string') : null;
  } catch { return null; }
}

/** A payment of this tab that is not confirmed yet. */
export function readPending(): Pending | null {
  for (const kind of ['clinic', 'new'] as const) {
    const id = get(session, ID_KEY[kind]);
    const slugs = isUuid(id) ? paidSlugs(id) : null;
    if (slugs) return { kind, id, slugs };
  }
  return null;
}

/** The payment is finished. Returns the cart entries it was for. */
export function settlePending(id: string): string[] {
  const slugs = paidSlugs(id);
  if (get(session, ID_KEY.clinic) === id) put(session, ID_KEY.clinic, null);
  if (slugs) put(local, SLUGS_KEY, null);
  return slugs ?? [];
}
