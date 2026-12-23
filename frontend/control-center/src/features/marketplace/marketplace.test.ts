import { describe, expect, it } from 'vitest';
import { PlatformApiError } from '@/lib/platform-api/errors';
import { buildStoreSeed } from '@/lib/platform-api/mock/store-seed';
import { moveItem, newBlock, removeItem, toBlockIn, toEditorBlock } from './blocks';
import { articleBody, articleForm, canGoLive, changedFields, changedProduct, groupBody, groupForm, productBody, productForm, serverErrors, siteItemBody, siteItemForm, toolBody, toolForm } from './forms';
import { imageFileProblem, imageSrc, marketplaceBase } from './images';
import { fromIst, toIst } from './ist';
import { formatPaise, gstToBasisPoints, paiseToRupees, priceValues, rupeesToPaise, totalWithGst } from './money';
import { seoChecklist } from './seo';

const seed = buildStoreSeed(new Date('2026-12-23T00:00:00Z'));

describe('price', () => {
  it('reads rupees as whole paise', () => {
    expect(['1299', '1299.5', '1299.05', '1,299.50', '1,00,000', ' 0.01 ', '1.15', '8.70'].map(rupeesToPaise)).toEqual([129900, 129950, 129905, 129950, 10000000, 1, 115, 870]);
    expect(['', 'abc', '-5', '1.999', '1e3', '12,', ',5', '.5', '99999999999999999999'].map(rupeesToPaise)).toEqual(Array(9).fill(null));
    expect([129950, 5, 100, null].map(paiseToRupees)).toEqual(['1299.50', '0.05', '1.00', '']);
    expect(formatPaise(12345678)).toBe('₹1,23,456.78');
  });

  it('adds GST in integers, half up', () => {
    expect(totalWithGst(10000, 1800)).toBe(11800);
    expect(totalWithGst(50, 500)).toBe(53); // 52.5
    expect(totalWithGst(10, 1200)).toBe(11); // 11.2
    expect(totalWithGst(10, 1500)).toBe(12); // 11.5
    expect(totalWithGst(999_999_999_999, 1)).toBe(1_000_100_000_000 - 1); // above 2^53 on the way
    expect(['18', '12.5', '0', '100', '100.01', '5.555', ''].map(gstToBasisPoints)).toEqual([1800, 1250, 0, 10000, null, null, null]);
  });

  it('sends the three values together, or three nulls', () => {
    expect(priceValues('1299.50', '12.5')).toEqual({ ok: true, values: { price_paise: 129950, gst_rate: 12.5, total_paise: 146194 } });
    expect(priceValues('', '18')).toEqual({ ok: true, values: { price_paise: null, gst_rate: null, total_paise: null } });
    expect(priceValues('0', '18')).toMatchObject({ ok: false, field: 'price_paise' });
    expect(priceValues('100', '')).toMatchObject({ ok: false, field: 'gst_rate' });
    expect(priceValues('9999999999', '18')).toMatchObject({ ok: false, field: 'price_paise' });
  });

  it('keeps the three together in an update', () => {
    const before = productBody(productForm(seed.products[0])).body;
    const after = productBody({ ...productForm(seed.products[0]), price: '900' }).body;
    expect(Object.keys(changedProduct(before, after)).sort()).toEqual(['gst_rate', 'price_paise', 'total_paise']);
    expect(changedProduct(before, { ...before, name: 'New' })).toEqual({ name: 'New' });
  });
});

describe('blocks', () => {
  const [a, b, c] = [newBlock('heading'), newBlock('text'), newBlock('list')];
  const keys = (rows: { key: string }[]) => rows.map((r) => r.key);

  it('moves by one and stays at the edge', () => {
    expect(keys(moveItem([a, b, c], b.key, -1))).toEqual(keys([b, a, c]));
    expect(keys(moveItem([a, b, c], b.key, 1))).toEqual(keys([a, c, b]));
    const all = [a, b, c];
    expect(moveItem(all, a.key, -1)).toBe(all);
    expect(moveItem(all, c.key, 1)).toBe(all);
    expect(moveItem(all, 'nope', 1)).toBe(all);
  });

  it('removes only the named one', () => {
    expect(keys(removeItem([a, b, c], b.key))).toEqual(keys([a, c]));
  });

  it('sends each type with only its own fields, and a picture without its url', () => {
    const sent = seed.posts[0].blocks.map(toEditorBlock).map(toBlockIn);
    expect(sent[2]).toEqual({ type: 'list', items: ['Feet flat on the floor', 'Elbows close to the body', 'Stand up every half hour'] });
    expect(sent[5]).toEqual({ type: 'image', path: '/store/posture.webp', alt: 'Side view of a relaxed sitting posture' });
    expect(sent.map((s) => Object.keys(s).sort().join())).toEqual(['text,type', 'text,type', 'items,type', 'text,type', 'text,title,type', 'alt,path,type', 'text,type,url']);
  });
});

describe('payloads', () => {
  it('never hold values that belong to the server', () => {
    const bodies = [
      articleBody(articleForm(seed.posts[0])).body,
      articleBody(articleForm()).body,
      toolBody(toolForm(seed.tools[0])).body,
      productBody(productForm(seed.products[0])).body,
      siteItemBody(siteItemForm(seed.siteItems[1])).body,
      groupBody(groupForm(seed.brands[0]), true).body,
    ];
    for (const body of bodies) {
      for (const key of ['read_minutes', 'published_at', 'id', 'created_at', 'updated_at', 'created_by_operator_id', 'image_url', 'cover_image_url', 'currency']) expect(body).not.toHaveProperty(key);
      expect(JSON.stringify(body)).not.toMatch(/read_minutes|published_at/);
    }
    expect(productBody(productForm(seed.products[0])).body.images).toEqual([{ path: '/store/bands.webp', alt: 'Resistance band set' }]);
  });

  it('an untouched form has no changes, a touched one only its own', () => {
    const post = seed.posts[0];
    const before = articleBody(articleForm(post)).body;
    expect(changedFields(before, articleBody(articleForm(post)).body)).toEqual({});
    expect(changedFields(before, articleBody({ ...articleForm(post), topic: 'Work ' }).body)).toEqual({ topic: 'Work' });
    expect(changedFields(before, articleBody({ ...articleForm(post), cover: null }).body)).toEqual({ cover_image_path: null });
  });

  it('a category is sent without a country', () => {
    expect(groupBody(groupForm(seed.categories[0]), false).body).not.toHaveProperty('country_code');
    expect(groupBody({ ...groupForm(), name: 'A', slug: 'a', country_code: 'I' }, true).errors).toHaveProperty('country_code');
  });

  it('marks what is missing', () => {
    expect(Object.keys(articleBody({ ...articleForm(), slug: 'Bad Slug', blocks: [newBlock('image'), { ...newBlock('link'), text: 'x', url: 'javascript:alert(1)' }] }).errors)).toEqual(['title', 'slug', 'summary', 'topic', 'blocks.0', 'blocks.1']);
    expect(articleBody(articleForm(seed.posts[0])).errors).toEqual({});
    expect(productBody(productForm(seed.products[0])).errors).toEqual({});
    expect(Object.keys(productBody(productForm()).errors)).toEqual(['name', 'slug', 'category_id']);
  });

  it('a tool without a product cannot go live', () => {
    expect(seed.tools.filter((t) => !canGoLive(t)).map((t) => t.slug)).toEqual(['vr-rehab']);
  });
});

describe('dates in IST', () => {
  it('converts both ways', () => {
    expect(toIst('2026-12-31T18:30:00Z')).toEqual({ day: '2027-01-01', time: '00:00' });
    expect(fromIst({ day: '2027-01-01', time: '' }, '23:59')).toBe('2027-01-01T23:59:00+05:30');
    expect(fromIst({ day: '', time: '10:00' }, '00:00')).toBeNull();
  });
  it('the end is after the start', () => {
    const form = { ...siteItemForm(), title: 'x', starts: { day: '2027-01-02', time: '10:00' }, ends: { day: '2027-01-02', time: '10:00' } };
    expect(siteItemBody(form).errors).toHaveProperty('ends_at');
    expect(siteItemBody({ ...form, ends: { day: '2027-01-02', time: '10:01' } }).errors).toEqual({});
  });
});

describe('search checklist', () => {
  const done = (form: ReturnType<typeof articleForm>) => Object.fromEntries(seoChecklist(form).map((c) => [c.id, c.done]));
  const good = { ...articleForm(seed.posts[0]), seo_title: 'Desk habits that keep your neck calm', slug: 'calm-neck-at-work' };

  it('passes a complete article', () => {
    expect(Object.values(done(good)).every(Boolean)).toBe(true);
  });

  it('checks each rule alone', () => {
    expect(done({ ...good, seo_title: '', title: 'Short' }).title).toBe(false);
    expect(done({ ...good, seo_title: 'x'.repeat(61) }).title).toBe(false);
    expect(done({ ...good, seo_description: 'x'.repeat(161) }).description).toBe(false);
    expect(done({ ...good, blocks: good.blocks.slice(1) }).headings).toBe(false);
    expect(done({ ...good, cover_alt: ' ' }).alt).toBe(false);
    expect(done({ ...good, questions: [] }).faq).toBe(false);
    expect(done({ ...good, blocks: good.blocks.filter((b) => b.type !== 'link') }).link).toBe(false);
    expect(done({ ...good, slug: 'a-b-c-d-e-f-g' }).slug).toBe(false);
    expect(done({ ...good, slug: '' }).slug).toBe(false);
  });
});

describe('pictures', () => {
  it('checks the file before sending', () => {
    expect(imageFileProblem({ type: 'image/webp', size: 10 * 1024 * 1024 })).toBeNull();
    expect(imageFileProblem({ type: 'image/webp', size: 10 * 1024 * 1024 + 1 })).toMatch(/10 MB/);
    expect(imageFileProblem({ type: 'image/svg+xml', size: 10 })).toMatch(/JPG/);
  });
  it('uses the marketplace for /store/ and a placeholder without it', () => {
    expect(imageSrc('/store/a.webp', marketplaceBase('https://shop.example/'))).toBe('https://shop.example/store/a.webp');
    expect(imageSrc('/store/a.webp', marketplaceBase(''))).toBeNull();
    expect(imageSrc('https://x.supabase.co/a.png', null)).toBe('https://x.supabase.co/a.png');
    expect(imageSrc('javascript:alert(1)', null)).toBeNull();
  });
});

describe('server messages', () => {
  it('go to the field or the row the server names', () => {
    const nested = new PlatformApiError(422, { code: 'VALIDATION_ERROR', message: 'text is required.', field: 'text' }, ['blocks', 2, 'heading', 'text']);
    expect(serverErrors(nested, ['blocks', 'text']).fields).toEqual({ 'blocks.2': 'This is required.' });
    const slug = new PlatformApiError(409, { code: 'CONFLICT', message: 'This slug is already used.', field: 'slug' });
    expect(serverErrors(slug, ['slug']).fields).toEqual({ slug: 'This slug is already used.' });
    expect(serverErrors(new PlatformApiError(500, { code: 'HTTP_500', message: 'The server had a problem.' }), ['slug'])).toEqual({ fields: {}, general: 'The server had a problem.' });
  });
});
