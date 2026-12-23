import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { PostBody } from '../components/store/PostBody';
import { cartCatalogue, restoreCart } from '../lib/cart';
import { articleJsonLd, jsonForScript } from '../lib/json-ld';
import { NEWSLETTER_DONE, NEWSLETTER_FAILED, subscribe } from '../lib/newsletter';
import { toolPrice } from '../lib/prices';
import { mapEquipment, mapImage, mapPostDetail, mapPosts, mapSiteItems, mapTools } from '../lib/store-map';
import { safeUrl } from '../lib/values';
import { equipment, posts, siteItems, tools } from './fixtures.mjs';

describe('mapping', () => {
  it('maps the tools', () => {
    const mapped = mapTools(tools);
    expect(mapped).toHaveLength(6);
    expect(mapped[0]).toMatchObject({ slug: 'posture', productKey: 'posture-tool', group: 'clinical', comingSoon: false, dark: false, image: { url: '/store/posture.webp', alt: '' } });
    expect(mapped.filter((tool) => tool.comingSoon).map((tool) => tool.slug)).toEqual(['clinical-decision-support', 'digital-prescription']);
  });

  it('groups brands by origin, and a brand without origin has no group', () => {
    expect(mapEquipment(equipment).map((product) => product.brand).slice(0, 2)).toEqual(['Indian brands', 'International brands']);
    const [first, second] = mapEquipment({ ...equipment, brands: [{ slug: 'bharat-physio', name: 'x', origin: null }], products: equipment.products.slice(0, 2) });
    expect([first.brand, second.brand, first.category]).toEqual([null, null, 'Beds']);
  });

  it('leaves out broken entries and survives a wrong answer', () => {
    expect(mapTools([null, { slug: 'x' }, { slug: 'x', name: 'X', state: 'hidden' }])).toEqual([]);
    for (const bad of [null, 'x', 4, {}, []]) {
      expect(mapTools(bad)).toEqual([]);
      expect(mapPosts(bad)).toEqual([]);
      expect(mapEquipment(bad)).toEqual([]);
      expect(mapSiteItems(bad)).toEqual({ websites: [], banners: [] });
      expect(mapPostDetail(bad)).toBeNull();
    }
  });

  it('takes pictures only from the web or /store/', () => {
    expect(mapImage({ url: 'https://cdn.example.com/a.webp', alt: 'A' })).toEqual({ url: 'https://cdn.example.com/a.webp', alt: 'A' });
    for (const url of ['javascript:alert(1)', 'data:image/png;base64,x', '//evil.example/x', '/store/../x', '/other/x.png']) expect(mapImage({ url, alt: '' })).toBeNull();
  });
});

describe('links and text', () => {
  it('accepts http and https only', () => {
    expect(safeUrl('https://example.com/a')).toBe('https://example.com/a');
    for (const url of ['javascript:alert(1)', ' https://x.example', 'data:text/html,x', '//x.example', '/a', 'https://', null]) expect(safeUrl(url)).toBeNull();
    expect(mapSiteItems({ ...siteItems, banners: [{ title: 'T', url: 'javascript:alert(1)' }] }).banners[0].url).toBeNull();
  });

  it('shows blocks as text and marks links', () => {
    const post = mapPostDetail({ ...posts[0], blocks: [
      { type: 'text', text: '<script>alert(1)</script>' },
      { type: 'link', text: 'Read', url: 'https://example.com' },
      { type: 'link', text: 'Bad', url: 'javascript:alert(1)' },
      { type: 'video', text: 'x' },
    ] });
    expect(renderToStaticMarkup(<PostBody blocks={post.blocks} />)).toBe('<p>&lt;script&gt;alert(1)&lt;/script&gt;</p><p><a href="https://example.com" rel="noopener noreferrer">Read</a></p><p>Bad</p>');
  });

  it('escapes "<" in JSON-LD and adds the FAQ only with questions', () => {
    const post = mapPostDetail({ ...posts[0], title: '</script><b>' });
    const [article, faq] = articleJsonLd(post);
    expect(jsonForScript(article)).not.toContain('<');
    expect(JSON.parse(jsonForScript(article)).headline).toBe('</script><b>');
    expect(faq).toMatchObject({ '@type': 'FAQPage' });
    expect(articleJsonLd({ ...post, questions: [] })).toHaveLength(1);
  });
});

describe('prices', () => {
  const plan = (over: object) => ({ billing_period: 'monthly', billing_interval: 1, total_paise: 118000, currency: 'INR', tools: [{ id: 'crm', name: 'CRM' }], ...over });

  it('takes the plan with exactly this one tool, monthly before yearly', () => {
    const plans = [
      plan({ billing_period: 'yearly', total_paise: 1180000 }),
      plan({ total_paise: 99900, tools: [{ id: 'crm' }, { id: 'posture-tool' }] }),
      plan({}),
    ];
    expect(toolPrice(plans, 'crm')).toEqual({ plan: 'Monthly plan', text: '₹1,180 incl. GST' });
    expect(toolPrice(plans.slice(0, 2), 'crm')).toEqual({ plan: 'Yearly plan', text: '₹11,800 incl. GST' });
    expect(toolPrice(plans, 'posture-tool')).toBeNull();
  });

  it('has no price for anything else', () => {
    for (const plans of [null, {}, [], [plan({ total_paise: '118000' })], [plan({ total_paise: 0 })], [plan({ billing_period: 'weekly' })], [plan({ currency: 'USD' })]]) expect(toolPrice(plans, 'crm')).toBeNull();
    expect(toolPrice([plan({})], null)).toBeNull();
    expect(toolPrice([plan({ total_paise: 117950 })], 'crm').text).toBe('₹1,179.50 incl. GST');
  });
});

describe('cart', () => {
  const saved = JSON.stringify(['posture', 'digital-prescription', 'gone', 'resistance-bands', 'posture', 7]);

  it('drops unknown and coming-soon entries once both lists loaded', () => {
    expect(restoreCart(saved, cartCatalogue(mapTools(tools), mapEquipment(equipment)))).toEqual(['posture', 'resistance-bands']);
  });

  it('keeps everything while the API is down, half down or empty', () => {
    const all = ['posture', 'digital-prescription', 'gone', 'resistance-bands'];
    expect(restoreCart(saved, cartCatalogue(null, null))).toEqual(all);
    expect(restoreCart(saved, cartCatalogue(mapTools(tools), null))).toEqual(all);
    expect(restoreCart(saved, cartCatalogue([], []))).toEqual(all);
  });

  it('survives broken storage', () => {
    for (const value of [null, 'nope', '{}']) expect(restoreCart(value, cartCatalogue(null, null))).toEqual([]);
  });
});

describe('newsletter', () => {
  it('sends the consent and reports honestly', async () => {
    const calls: [string, RequestInit][] = [];
    const send = (status: number) => (async (url: string, init: RequestInit) => { calls.push([url, init]); return new Response('{}', { status }); }) as typeof fetch;
    expect(await subscribe('https://api.example/', 'a@b.in', send(200))).toBe(NEWSLETTER_DONE);
    expect(calls[0][0]).toBe('https://api.example/api/v1/marketplace/public/store/newsletter');
    expect(JSON.parse(calls[0][1].body as string)).toEqual({ email: 'a@b.in', consent: true });
    expect(await subscribe('https://api.example', 'a@b.in', send(429))).toBe(NEWSLETTER_FAILED);
    expect(await subscribe(undefined, 'a@b.in', send(200))).toBe(NEWSLETTER_FAILED);
    expect(await subscribe('https://api.example', 'a@b.in', (async () => { throw new Error(); }) as typeof fetch)).toBe(NEWSLETTER_FAILED);
  });
});
