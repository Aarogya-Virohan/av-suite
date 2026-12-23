'use client';

import { Menu } from 'lucide-react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useRef, useState, type FocusEvent } from 'react';
import { useCart } from './Cart';

const links = [
  { href: '/#tools', label: 'Tools', match: '/tools' },
  { href: '/equipment', label: 'Equipment', match: '/equipment' },
  { href: '/blog', label: 'Blog', match: '/blog' },
  { href: '/#questions', label: 'Help', match: '' },
];

/** One bar on every page. Up to 860px the links move into the menu (store.css). */
export function SiteHeader() {
  const { count, open: openCart } = useCart();
  const path = usePathname();
  const [menu, setMenu] = useState(false);
  const nav = useRef<HTMLElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const close = () => setMenu(false);
  const outside = (target: EventTarget | null) => target instanceof Node && !nav.current?.contains(target) && !button.current?.contains(target);

  useEffect(() => {
    if (!menu) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      setMenu(false);
      button.current?.focus();
    };
    const onPointer = (event: PointerEvent) => { if (outside(event.target)) setMenu(false); };
    document.addEventListener('keydown', onKey);
    document.addEventListener('pointerdown', onPointer);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('pointerdown', onPointer);
    };
  }, [menu]);

  // Tab past the last link closes the menu, so it never covers the focused part of the page.
  const onBlur = (event: FocusEvent) => { if (outside(event.relatedTarget)) close(); };

  return (
    <header className="site-header">
      <div className="w bar">
        <Link className="logo" href="/" aria-label="Marketplace home"><img src="/store/logo.webp" alt="Aarogya Virohan" /></Link>
        <button type="button" className="b b2 menu" ref={button} aria-expanded={menu} aria-controls="site-menu" onClick={() => setMenu(!menu)}><Menu size={18} aria-hidden="true" />Menu</button>
        <nav id="site-menu" aria-label="Main" className={menu ? 'open' : undefined} ref={nav} onBlur={onBlur}>
          {links.map((link) => <Link key={link.label} href={link.href} onClick={close} className={link.match && path.startsWith(link.match) ? 'on' : undefined}>{link.label}</Link>)}
          <Link className={path === '/account' ? 'in-menu on' : 'in-menu'} href="/account" onClick={close}>My account</Link>
        </nav>
        <button type="button" className="b b2 cart" onClick={openCart}>Cart<span className="n">{count}</span></button>
        <Link className="b b1 account" href="/account">My account</Link>
      </div>
    </header>
  );
}
