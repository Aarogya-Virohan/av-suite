'use client';

import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { restoreCart, type CartCatalogue, type CartItem } from '../../lib/cart';
import { hasPrice } from '../../lib/cart-pay';
import { settlePending, type Pending } from '../../lib/pay-store';
import type { Proof } from '../../lib/pay-api';
import { Pay, type PayHandle } from './Pay';
import { Picture } from './Picture';

interface CartState {
  count: number;
  add: (item: CartItem) => void;
  /** Adds several entries at once and shows the cart. */
  addAll: (items: CartItem[]) => void;
  open: () => void;
  /** Goes up when a payment of the signed-in clinic is confirmed. */
  payments: number;
  /** Razorpay's answer for a checkout of this visit. */
  proofOf: (checkoutId: string) => Proof | null;
  /** The payment is confirmed or closed. Only then the paid tools leave the cart. */
  finish: (checkoutId: string, paid: boolean) => void;
}

const CartContext = createContext<CartState | null>(null);
const STORAGE_KEY = 'av-store-cart';

export function CartProvider({ catalogue, children }: { catalogue: CartCatalogue; children: ReactNode }) {
  const [slugs, setSlugs] = useState<string[]>([]);
  // Things added from a page that loaded after the catalogue did.
  const [added, setAdded] = useState<CartItem[]>([]);
  // The server's list can be five minutes old, so the payment part may replace it.
  const [prices, setPrices] = useState(catalogue.prices);
  const [shown, setShown] = useState(false);
  const [payments, setPayments] = useState(0);
  const dialog = useRef<HTMLDialogElement>(null);
  const pay = useRef<PayHandle>(null);
  const proof = useRef<{ id: string; value: Proof | null } | null>(null);
  const current = useRef<string[]>([]);

  useEffect(() => {
    try {
      const saved = restoreCart(localStorage.getItem(STORAGE_KEY), catalogue);
      current.current = saved;
      setSlugs(saved);
    } catch { /* storage can be blocked: the cart then lasts for this visit only */ }
  }, []);

  const known = [...catalogue.items, ...added];
  const items = slugs.flatMap((slug) => known.find((entry) => entry.slug === slug) ?? []);

  const save = useCallback((next: string[]) => {
    current.current = next;
    setSlugs(next);
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(next)); } catch { /* same as above */ }
  }, []);
  const remove = useCallback((gone: string[]) => save(current.current.filter((slug) => !gone.includes(slug))), [save]);

  const show = useCallback(() => {
    if (!dialog.current?.open) dialog.current?.showModal();
    setShown(true);
  }, []);
  const hide = useCallback(() => dialog.current?.close(), []);

  function open() {
    // Nothing may cover the payment window.
    if (pay.current?.fresh() !== false) show();
  }

  function put(list: CartItem[]) {
    setAdded((before) => [...before, ...list]);
    save([...new Set([...current.current, ...list.map((item) => item.slug)])]);
  }

  function addAll(list: CartItem[]) {
    put(list);
    open();
  }

  const finish = useCallback((checkoutId: string, paid: boolean) => {
    const bought = settlePending(checkoutId);
    if (paid) remove(bought);
    pay.current?.finished(checkoutId);
  }, [remove]);
  const proofOf = useCallback((id: string) => (proof.current?.id === id ? proof.current.value : null), []);
  const onPaid = useCallback((pending: Pending, value: Proof | null) => { proof.current = { id: pending.id, value }; }, []);
  const onClinicPaid = useCallback(() => setPayments((count) => count + 1), []);

  const isOpen = prices.length > 0;
  const note = (item: CartItem) => {
    if (!isOpen) return item.note;
    return item.kind === 'tool' && !hasPrice(item, prices) ? 'Price at launch' : item.note;
  };

  return (
    <CartContext.Provider value={{ count: slugs.length, add: (item) => addAll([item]), addAll, open, payments, proofOf, finish }}>
      {children}
      <dialog ref={dialog} aria-label="Cart" onClose={() => setShown(false)} onClick={(event) => { if (event.target === dialog.current) hide(); }}>
        <Pay ref={pay} items={items} catalogue={known} empty={slugs.length === 0} prices={prices} setPrices={setPrices} shown={shown} show={show} hide={hide} remove={remove} put={put} proofOf={proofOf} finish={finish} onPaid={onPaid} onClinicPaid={onClinicPaid}>
          {slugs.length === 0 && <p>Your cart is empty. Add a tool or a piece of equipment.</p>}
          {items.map((item) => (
            <div className="rw" key={item.slug}>
              <Picture image={item.image} />
              <div><b>{item.name}</b><small>{note(item)}</small></div>
              <button type="button" className="b b2" onClick={() => remove([item.slug])} aria-label={`Remove ${item.name}`}>Remove</button>
            </div>
          ))}
          {items.length < slugs.length && <p>We could not load everything in your cart right now. It is still saved.</p>}
        </Pay>
      </dialog>
    </CartContext.Provider>
  );
}

export function useCart(): CartState {
  const value = useContext(CartContext);
  if (!value) throw new Error('useCart must be used within CartProvider.');
  return value;
}

export function AddButton({ item, quiet = false }: { item: CartItem; quiet?: boolean }) {
  const { add } = useCart();
  return <button type="button" className={`b ${quiet ? 'b2' : 'b1'}`} onClick={() => add(item)} aria-label={`Add ${item.name} to cart`}>Add to cart</button>;
}
