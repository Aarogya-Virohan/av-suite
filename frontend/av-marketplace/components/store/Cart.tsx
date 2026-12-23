'use client';

import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { restoreCart, type CartCatalogue, type CartItem } from '../../lib/cart';
import { Picture } from './Picture';

interface CartState {
  count: number;
  add: (item: CartItem) => void;
  open: () => void;
}

const CartContext = createContext<CartState | null>(null);
const STORAGE_KEY = 'av-store-cart';

export function CartProvider({ catalogue, children }: { catalogue: CartCatalogue; children: ReactNode }) {
  const [slugs, setSlugs] = useState<string[]>([]);
  // Things added from a page that loaded after the catalogue did.
  const [added, setAdded] = useState<CartItem[]>([]);
  const [message, setMessage] = useState('');
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    try {
      setSlugs(restoreCart(localStorage.getItem(STORAGE_KEY), catalogue));
    } catch { /* storage can be blocked: the cart then lasts for this visit only */ }
  }, []);

  const items = slugs.flatMap((slug) => [...catalogue.items, ...added].find((entry) => entry.slug === slug) ?? []);

  function save(next: string[]) {
    setSlugs(next);
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(next)); } catch { /* same as above */ }
  }

  function open() {
    setMessage('');
    if (!dialog.current?.open) dialog.current?.showModal();
  }

  function add(item: CartItem) {
    setAdded((list) => [...list, item]);
    if (!slugs.includes(item.slug)) save([...slugs, item.slug]);
    open();
  }

  return (
    <CartContext.Provider value={{ count: slugs.length, add, open }}>
      {children}
      <dialog ref={dialog} aria-label="Cart" onClick={(event) => { if (event.target === dialog.current) dialog.current?.close(); }}>
        <div className="cd">
          <div className="cd-top"><h2>Your cart</h2><button type="button" className="b b2" onClick={() => dialog.current?.close()}>Close</button></div>
          <div className="cd-items">
            {slugs.length === 0 && <p>Your cart is empty. Add a tool or a piece of equipment.</p>}
            {items.map((item) => (
              <div className="rw" key={item.slug}>
                <Picture image={item.image} />
                <div><b>{item.name}</b><small>{item.note}</small></div>
                <button type="button" className="b b2" onClick={() => save(slugs.filter((entry) => entry !== item.slug))} aria-label={`Remove ${item.name}`}>Remove</button>
              </div>
            ))}
            {items.length < slugs.length && <p>We could not load everything in your cart right now. It is still saved.</p>}
          </div>
          <p role="status">{message || 'Prices will show here at launch.'}</p>
          <button type="button" className="b b1" disabled={slugs.length === 0} onClick={() => setMessage('Online payment is not open yet.')}>Continue to payment</button>
        </div>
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
