import { afterEach, describe, expect, it, vi } from 'vitest';

async function imgSrc(store?: string, marketplace?: string): Promise<string> {
  vi.resetModules();
  vi.stubEnv('NEXT_PUBLIC_STORE_IMAGE_ORIGIN', store);
  vi.stubEnv('NEXT_PUBLIC_MARKETPLACE_URL', marketplace);
  const { default: config } = await import('../../next.config');
  const headers = (await config.headers!())[0].headers;
  const csp = headers.find((h) => h.key === 'Content-Security-Policy')!.value;
  return csp.split(';').map((d) => d.trim()).find((d) => d.startsWith('img-src'))!;
}

describe('img-src', () => {
  afterEach(() => vi.unstubAllEnvs());
  const BASE = "img-src 'self' blob: data:";

  it('is unchanged without the env values', async () => {
    expect(await imgSrc()).toBe(BASE);
    expect(await imgSrc('', ' ')).toBe(BASE);
  });

  it('adds the two exact origins', async () => {
    expect(await imgSrc('https://abc.supabase.co/', 'https://shop.example/tools')).toBe(`${BASE} https://abc.supabase.co https://shop.example`);
    expect(await imgSrc(undefined, 'http://localhost:3004')).toBe(`${BASE} http://localhost:3004`);
  });

  it('ignores anything that is not one plain origin', async () => {
    for (const bad of ['https://*.supabase.co', '*', 'https:', 'data:', 'http://shop.example', "https://a.b;script-src *", 'not a url']) expect(await imgSrc(bad), bad).toBe(BASE);
  });
});
