import { createServer, type IncomingMessage, type Server } from 'node:http';
import type { AddressInfo } from 'node:net';
import { afterAll, beforeAll, beforeEach, describe, expect, it } from 'vitest';
import type { PlatformApi } from './api';
import { createHttpPlatformApi } from './http';
import { toPlatformApiError } from './http-errors';
import { MockPlatformBackend } from './mock/backend';
import type { ContentPostFields, StoreProductFields } from './types';

const PNG = () => new File([new Uint8Array([137, 80, 78, 71])], 'a.png', { type: 'image/png' });
const POST: ContentPostFields = {
  kind: 'article', slug: 'new-post', title: 'New', summary: 'Text', topic: 'Care', reader: null, author_name: null, cover_image_path: null, cover_alt: null,
  blocks: [{ type: 'image', path: 'uploads/a.png', alt: '' }], questions: [], seo_title: null, seo_description: null, status: 'draft',
};

describe('http: /platform/store', () => {
  let server: Server;
  let api: PlatformApi;
  let seen: { line: string; type: string | undefined; auth: string | undefined; body: string }[] = [];

  beforeAll(async () => {
    server = createServer((req: IncomingMessage, res) => {
      const parts: Buffer[] = [];
      req.on('data', (c: Buffer) => parts.push(c));
      req.on('end', () => {
        seen.push({ line: `${req.method} ${req.url}`, type: req.headers['content-type'], auth: req.headers.authorization, body: Buffer.concat(parts).toString('latin1') });
        res.setHeader('Content-Type', 'application/json');
        res.end(JSON.stringify({ data: null, meta: {} }));
      });
    });
    await new Promise<void>((resolve) => server.listen(0, resolve));
    api = createHttpPlatformApi(`http://127.0.0.1:${(server.address() as AddressInfo).port}`, () => 'tok', () => undefined);
  });
  afterAll(() => new Promise((resolve) => server.close(resolve)));
  beforeEach(() => {
    seen = [];
  });

  it('uploads a picture as multipart, field "file", not as JSON', async () => {
    await api.uploadStoreImage(PNG());
    expect(seen[0].line).toBe('POST /api/v1/platform/store/images');
    expect(seen[0].type).toMatch(/^multipart\/form-data; ?boundary=.+/);
    expect(seen[0].body).toMatch(/name="file"; filename="a.png"/);
    expect(seen[0].body).toContain('Content-Type: image/png');
    expect(seen[0].auth).toBe('Bearer tok');
    await api.updateStoreTool('t1', { name: 'A' });
    expect(seen[1].type).toMatch(/^application\/json/);
  });

  it('uses the paths of the contract', async () => {
    const product = { slug: 'a' } as StoreProductFields;
    await api.listStoreTools();
    await api.updateStoreTool('t1', {});
    await api.listStoreCategories();
    await api.updateStoreCategory('c1', {});
    await api.listStoreBrands();
    await api.updateStoreBrand('b1', {});
    await api.listStoreProducts({ page: 2, page_size: 25 });
    await api.createStoreProduct(product);
    await api.updateStoreProduct('p1', {});
    await api.listPosts({ page: 1, page_size: 25 });
    await api.createPost(POST);
    await api.getPost('a1');
    await api.updatePost('a1', {});
    await api.deletePost('a1');
    await api.listSiteItems();
    await api.updateSiteItem('s1', {});
    await api.deleteSiteItem('s1');
    await api.getNewsletterCount();
    expect(seen.map((s) => s.line.replace('/api/v1/platform/store', ''))).toEqual([
      'GET /tools', 'PATCH /tools/t1', 'GET /categories', 'PATCH /categories/c1', 'GET /brands', 'PATCH /brands/b1',
      'GET /products?page=2&page_size=25', 'POST /products', 'PATCH /products/p1',
      'GET /posts?page=1&page_size=25', 'POST /posts', 'GET /posts/a1', 'PATCH /posts/a1', 'DELETE /posts/a1',
      'GET /site-items', 'PATCH /site-items/s1', 'DELETE /site-items/s1', 'GET /newsletter',
    ]);
  });

  it('keeps the full place of a validation error and the old field value', () => {
    const error = toPlatformApiError(422, { detail: [{ loc: ['body', 'blocks', 2, 'heading', 'text'], msg: 'x', type: 'string_too_short' }] });
    expect(error.field).toBe('text');
    expect(error.path).toEqual(['blocks', 2, 'heading', 'text']);
  });
});

describe('mock: /platform/store follows the contract', () => {
  let owner: PlatformApi;
  let support: PlatformApi;

  beforeEach(async () => {
    const backend = new MockPlatformBackend({ now: () => new Date('2026-12-23T10:00:00Z') });
    const signIn = async (email: string) => {
      let token: string | null = null;
      const api = backend.api(() => token);
      const { data } = await api.login({ email, password: 'correct-horse' });
      token = (await api.verifyMfa({ challenge_token: data.challenge_token, code: '123456' })).data.access_token;
      return api;
    };
    owner = await signIn('onkar@av-console.mock');
    support = await signIn('support@av-console.mock');
  });

  it('lets Support read everything and change nothing', async () => {
    const [tool] = (await support.listStoreTools()).data;
    const [category] = (await support.listStoreCategories()).data;
    const [brand] = (await support.listStoreBrands()).data;
    const [product] = (await support.listStoreProducts({})).data;
    const [post] = (await support.listPosts({})).data;
    const [siteItem] = (await support.listSiteItems()).data;
    expect((await support.getNewsletterCount()).data).toEqual({ total: 148, active: 131 });
    const writes = [
      support.updateStoreTool(tool.id, {}), support.createStoreCategory(category), support.updateStoreCategory(category.id, {}), support.createStoreBrand(brand), support.updateStoreBrand(brand.id, {}),
      support.createStoreProduct(product), support.updateStoreProduct(product.id, {}), support.createPost(POST), support.updatePost(post.id, {}), support.deletePost(post.id),
      support.createSiteItem(siteItem), support.updateSiteItem(siteItem.id, {}), support.deleteSiteItem(siteItem.id), support.uploadStoreImage(PNG()),
    ];
    for (const result of await Promise.allSettled(writes)) expect(result).toMatchObject({ status: 'rejected', reason: { status: 403, code: 'FORBIDDEN' } });
  });

  it('refuses unknown fields, single price values and a used slug', async () => {
    const [a, b] = (await owner.listStoreProducts({})).data;
    await expect(owner.updateStoreProduct(a.id, { published_at: 'x' } as never)).rejects.toMatchObject({ status: 422, field: 'published_at' });
    await expect(owner.updateStoreProduct(a.id, { price_paise: 100 })).rejects.toMatchObject({ status: 422, field: 'price_paise' });
    await expect(owner.updateStoreProduct(a.id, { slug: b.slug })).rejects.toMatchObject({ status: 409, field: 'slug' });
    await expect(owner.updatePost((await owner.listPosts({})).data[0].id, { read_minutes: 4 } as never)).rejects.toMatchObject({ status: 422 });
    expect((await owner.updateStoreProduct(a.id, { price_paise: null, gst_rate: null, total_paise: null })).data.total_paise).toBeNull();
  });

  it('keeps a tool without a product from going live', async () => {
    const tool = (await owner.listStoreTools()).data.find((t) => !t.product_key)!;
    await expect(owner.updateStoreTool(tool.id, { state: 'live' })).rejects.toMatchObject({ status: 422, field: 'state' });
  });

  it('sets published_at once and deletes only what is not published', async () => {
    const post = (await owner.createPost(POST)).data;
    expect(post).toMatchObject({ status: 'draft', published_at: null, read_minutes: 1 });
    const live = (await owner.updatePost(post.id, { status: 'published' })).data;
    expect(live.published_at).not.toBeNull();
    await expect(owner.deletePost(post.id)).rejects.toMatchObject({ status: 409 });
    expect((await owner.updatePost(post.id, { status: 'draft' })).data.published_at).toBe(live.published_at);
    await owner.deletePost(post.id);
    await expect(owner.getPost(post.id)).rejects.toMatchObject({ status: 404 });
  });

  it('checks the end date against the saved start', async () => {
    const banner = (await owner.listSiteItems()).data.find((i) => i.starts_at)!;
    await expect(owner.updateSiteItem(banner.id, { ends_at: '2026-12-01T00:00:00+05:30' })).rejects.toMatchObject({ status: 422, field: 'ends_at' });
  });

  it('keeps marketplace changes over a reload', async () => {
    const first = new MockPlatformBackend();
    const again = new MockPlatformBackend({ state: JSON.parse(JSON.stringify(first.exportState())) });
    expect(again.exportState().store?.tools).toHaveLength(5);
    const old = first.exportState();
    delete old.store;
    expect(new MockPlatformBackend({ state: old }).exportState().store?.tools).toHaveLength(5);
  });
});
