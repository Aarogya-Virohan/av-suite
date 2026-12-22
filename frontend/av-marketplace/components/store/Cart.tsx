'use client';

import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { equipment, image, tools } from '../../data/store';

interface CartState {
  count: number;
  add: (slug: string) => void;
  open: () => void;
}

const CartContext = createContext<CartState | null>(null);
const STORAGE_KEY = 'av-store-cart';

function findItem(slug: string) {
  const tool = tools.find((entry) => entry.slug === slug && !entry.comingSoon);
  if (tool) return { slug, name: tool.name, image: tool.image, note: 'Monthly plan' };
  const product = equipment.find((entry) => entry.slug === slug);
  return product ? { slug, name: product.name, image: product.image, note: 'One item' } : null;
}

export function CartProvider({ children }: { children: ReactNode }) {
  const [slugs, setSlugs] = useState<string[]>([]);
  const [message, setMessage] = useState('');
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    try {
      const saved: unknown = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '[]');
      if (Array.isArray(saved)) setSlugs([...new Set(saved.filter((slug) => typeof slug === 'string' && findItem(slug)))]);
    } catch { /* storage can be blocked: the cart then lasts for this visit only */ }
  }, []);

  function save(next: string[]) {
    setSlugs(next);
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(next)); } catch { /* same as above */ }
  }

  function open() {
    setMessage('');
    if (!dialog.current?.open) dialog.current?.showModal();
  }

  function add(slug: string) {
    if (findItem(slug) && !slugs.includes(slug)) save([...slugs, slug]);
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
            {slugs.map((slug) => {
              const item = findItem(slug);
              return item && (
                <div className="rw" key={slug}>
                  <img src={image(item.image)} alt="" />
                  <div><b>{item.name}</b><small>{item.note}</small></div>
                  <button type="button" className="b b2" onClick={() => save(slugs.filter((entry) => entry !== slug))} aria-label={`Remove ${item.name}`}>Remove</button>
                </div>
              );
            })}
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

export function AddButton({ slug, name, quiet = false }: { slug: string; name: string; quiet?: boolean }) {
  const { add } = useCart();
  return <button type="button" className={`b ${quiet ? 'b2' : 'b1'}`} onClick={() => add(slug)} aria-label={`Add ${name} to cart`}>Add to cart</button>;
}
