import Link from 'next/link';
import type { SiteItem } from '../../lib/store-types';

/** `sites` are the same store items as on Home. null = they could not be loaded. */
export function SiteFooter({ sites, preview }: { sites: SiteItem[] | null; preview: boolean }) {
  return (
    <footer className="site-footer">
      <div className="w">
        <div><h2>Start with one tool this week</h2><Link className="b b3" href="/#tools">Explore tools</Link></div>
        <div className="c"><b>Marketplace</b><Link href="/#tools">Tools</Link><Link href="/equipment">Equipment</Link><Link href="/blog">Blog</Link><Link href="/account">My account</Link></div>
        {sites && sites.length > 0 && <div className="c"><b>Our websites</b>{sites.map((site) => (
          site.url ? <a key={site.title} href={site.url} rel="noopener noreferrer">{site.title}</a> : <span key={site.title}>{site.title}</span>
        ))}</div>}
        <div className="c"><b>Help</b><Link href="/#questions">Common questions</Link><Link href="/blog#newsletter">Newsletter</Link></div>
      </div>
      {preview && <p className="w preview">Preview with sample content</p>}
    </footer>
  );
}
