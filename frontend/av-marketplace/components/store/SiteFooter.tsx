import Link from 'next/link';

export function SiteFooter() {
  return (
    <footer className="site-footer"><div className="w">
      <div><h2>Start with one tool this week</h2><Link className="b b3" href="/#tools">Explore tools</Link></div>
      <div className="c"><b>Marketplace</b><Link href="/#tools">Tools</Link><Link href="/equipment">Equipment</Link><Link href="/blog">Blog</Link><Link href="/account">My account</Link></div>
      <div className="c"><b>Our websites</b><Link href="/#websites">Aarogya Virohan</Link><Link href="/#websites">Evidence Sphere</Link></div>
      <div className="c"><b>Help</b><Link href="/#questions">Common questions</Link><Link href="/blog#newsletter">Newsletter</Link></div>
    </div></footer>
  );
}
