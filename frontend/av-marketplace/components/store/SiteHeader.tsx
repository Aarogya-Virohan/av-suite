'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useCart } from './Cart';

const links = [
  { href: '/#tools', label: 'Tools', match: '/tools' },
  { href: '/equipment', label: 'Equipment', match: '/equipment' },
  { href: '/blog', label: 'Blog', match: '/blog' },
  { href: '/#questions', label: 'Help', match: '' },
];

export function SiteHeader({ preview }: { preview: boolean }) {
  const { count, open } = useCart();
  const path = usePathname();
  return (
    <>
      <nav className="w sites" aria-label="Our websites">
        <Link href="/#websites">Aarogya Virohan</Link><b>Marketplace</b><Link href="/#websites">Evidence Sphere</Link>
        {preview && <span>Preview with sample content</span>}
      </nav>
      <header className="site-header">
        <div className="bar">
          <Link href="/" aria-label="Marketplace home"><img src="/store/logo.webp" alt="Aarogya Virohan" /></Link>
          <nav aria-label="Main">
            {links.map((link) => <Link key={link.label} href={link.href} className={link.match && path.startsWith(link.match) ? 'on' : undefined}>{link.label}</Link>)}
          </nav>
          <div className="r">
            <button type="button" className="b b2" onClick={open}>Cart<span className="n">{count}</span></button>
            <Link className="b b1" href="/account"><span className="my">My&nbsp;</span>account</Link>
          </div>
        </div>
      </header>
    </>
  );
}
