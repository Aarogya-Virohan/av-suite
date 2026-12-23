import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { OpenTools } from '../components/store/Account';
import { CartProvider } from '../components/store/Cart';
import { SiteFooter } from '../components/store/SiteFooter';
import { SiteHeader } from '../components/store/SiteHeader';
import { accountTools, toolsHomeUrl } from '../lib/account';
import { cartCatalogue } from '../lib/cart';
import { mapSiteItems } from '../lib/store-map';
import { siteItems } from './fixtures.mjs';

vi.mock('next/navigation', () => ({ usePathname: () => '/equipment' }));

const PREVIEW = 'Preview with sample content';

describe('header', () => {
  const html = renderToStaticMarkup(<CartProvider catalogue={cartCatalogue(null, null)}><SiteHeader /></CartProvider>);

  it('is one navigation bar, without other websites or the preview words', () => {
    expect(html.match(/<nav/g)).toHaveLength(1);
    for (const words of ['Evidence Sphere', '>Marketplace<', PREVIEW]) expect(html).not.toContain(words);
  });

  it('has a menu button that starts closed and points at the links', () => {
    expect(html).toContain('aria-expanded="false" aria-controls="site-menu"');
    const menu = html.slice(html.indexOf('<nav id="site-menu"'), html.indexOf('</nav>'));
    expect([...menu.matchAll(/>([^<>]+)<\/a>/g)].map((match) => match[1])).toEqual(['Tools', 'Equipment', 'Blog', 'Help', 'My account']);
  });
});

describe('footer', () => {
  const footer = (data: unknown, preview = false) => renderToStaticMarkup(<SiteFooter sites={data === null ? null : mapSiteItems(data).websites} preview={preview} />);

  it('takes the websites from the store: a link with an address, plain text without', () => {
    const html = footer({ ...siteItems, websites: [{ title: 'Site one', url: 'https://one.example' }, { title: 'Site two', url: null }, { title: 'Site three', url: 'javascript:alert(1)' }] });
    expect(html).toContain('<a href="https://one.example" rel="noopener noreferrer">Site one</a>');
    expect(html).toContain('<span>Site two</span><span>Site three</span>');
  });

  it('leaves the column out when there is nothing to show', () => {
    expect(footer(siteItems)).toContain('Our websites');
    for (const data of [null, { websites: [] }]) expect(footer(data)).not.toContain('Our websites');
  });

  it('shows the preview words only before launch', () => {
    expect(footer(siteItems, true)).toContain(PREVIEW);
    expect(footer(siteItems)).not.toContain(PREVIEW);
  });
});

describe('open my tools', () => {
  it('builds the address with and without a trailing slash or a path', () => {
    for (const url of ['https://crm.example', 'https://crm.example/', 'https://crm.example//']) expect(toolsHomeUrl(url)).toBe('https://crm.example/home');
    for (const url of ['https://crm.example/crm', 'https://crm.example/crm/']) expect(toolsHomeUrl(url)).toBe('https://crm.example/crm/home');
    for (const url of [null, '', '/crm', 'javascript:alert(1)']) expect(toolsHomeUrl(url)).toBeNull();
  });

  it('shows only with an address and an active tool', () => {
    const show = (crmUrl: string | null, installed: unknown) => renderToStaticMarkup(<OpenTools crmUrl={crmUrl} owned={installed && accountTools(installed, { status: 404, data: null }, [])} />);
    const tool = (is_effective: boolean) => [{ product_key: 'posture-tool', name: 'Posture', is_effective }];
    expect(show('https://crm.example/', tool(true))).toBe('<div class="open-tools"><a class="b b1" href="https://crm.example/home" rel="noopener noreferrer">Open my tools</a><small>You may need to sign in once more.</small></div>');
    for (const html of [show(null, tool(true)), show('https://crm.example', tool(false)), show('https://crm.example', []), show('https://crm.example', null)]) expect(html).toBe('');
  });
});
