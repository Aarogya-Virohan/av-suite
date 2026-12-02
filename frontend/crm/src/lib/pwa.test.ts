// @vitest-environment node
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import vm from 'node:vm';
import { describe, expect, it, vi } from 'vitest';
import { buildManifest, scopeFor } from './pwa';

const PUBLIC = join(__dirname, '..', '..', 'public');

describe('manifest (D-048)', () => {
  it('hub build: everything under /crm', () => {
    const m = buildManifest('/crm');
    expect(m.name).toBe('AV Suite');
    expect(m.short_name).toBe('AV Suite');
    expect(m.display).toBe('standalone');
    expect(m.start_url).toBe('/crm/dashboard');
    expect(m.scope).toBe('/crm/');
    expect(m.start_url.startsWith(m.scope)).toBe(true);
    expect(m.icons.map((i) => i.src)).toEqual(['/crm/pwa/icon-192.png', '/crm/pwa/icon-512.png', '/crm/pwa/icon-maskable-512.png']);
  });

  it('standalone build (no base path): root paths, no double slash', () => {
    const m = buildManifest('');
    expect(m.start_url).toBe('/dashboard');
    expect(m.scope).toBe('/');
    expect(m.icons.every((i) => i.src.startsWith('/pwa/') && !i.src.includes('//'))).toBe(true);
    expect(buildManifest('/crm/').start_url).toBe('/crm/dashboard');
    expect(scopeFor('/crm/')).toBe('/crm/');
  });

  it('has 192, 512 and a maskable 512 icon', () => {
    const icons = buildManifest('/crm').icons;
    expect(icons.find((i) => i.sizes === '192x192' && i.purpose === 'any')).toBeTruthy();
    expect(icons.find((i) => i.sizes === '512x512' && i.purpose === 'any')).toBeTruthy();
    expect(icons.find((i) => i.sizes === '512x512' && i.purpose === 'maskable')).toBeTruthy();
  });

  it('icon files exist and are PNG of the declared size', () => {
    for (const [file, size] of [['icon-192.png', 192], ['icon-512.png', 512], ['icon-maskable-512.png', 512], ['apple-touch-icon.png', 180]] as const) {
      const buf = readFileSync(join(PUBLIC, 'pwa', file));
      expect(buf.subarray(1, 4).toString()).toBe('PNG');
      expect(buf.readUInt32BE(16)).toBe(size);
      expect(buf.readUInt32BE(20)).toBe(size);
    }
  });
});

/** Loads public/sw.js in a sandbox with a fake worker scope. */
function loadWorker(scope: string) {
  const listeners: Record<string, (e: unknown) => void> = {};
  const store = new Map<string, unknown>();
  const put = vi.fn(async (req: { url: string }) => void store.set(req.url, true));
  const cache = {
    addAll: vi.fn(async () => undefined),
    put,
    match: vi.fn(async (req: { url?: string } | string) => (store.has(typeof req === 'string' ? req : (req.url ?? '')) ? ({ cached: true } as unknown) : undefined)),
    keys: vi.fn(async () => []),
    delete: vi.fn(async () => true),
  };
  const fetchMock = vi.fn(async () => ({ ok: true, type: 'basic', clone() { return this; } }));
  const sandbox = {
    self: {
      registration: { scope: `https://app.test${scope}` },
      location: { origin: 'https://app.test' },
      addEventListener: (type: string, fn: (e: unknown) => void) => (listeners[type] = fn),
      skipWaiting: vi.fn(),
      clients: { claim: vi.fn() },
    },
    caches: { open: vi.fn(async () => cache), match: vi.fn(async () => undefined), keys: vi.fn(async () => []), delete: vi.fn() },
    fetch: fetchMock,
    URL,
    Promise,
    Response: { error: () => 'network-error' },
  };
  vm.runInNewContext(readFileSync(join(PUBLIC, 'sw.js'), 'utf8'), sandbox);
  const handle = (init: { url: string; method?: string; mode?: string; headers?: Record<string, string> }) => {
    const respondWith = vi.fn();
    const headers = init.headers ?? {};
    listeners.fetch({
      request: { url: init.url, method: init.method ?? 'GET', mode: init.mode ?? 'cors', headers: { has: (k: string) => k in headers } },
      respondWith,
    });
    return respondWith;
  };
  return { handle, put, fetchMock, sandbox, cache };
}

describe('service worker (D-048): never caches API or patient data', () => {
  for (const scope of ['/crm/', '/']) {
    const p = (path: string) => `https://app.test${scope}${path}`;

    it(`scope ${scope}: leaves API, other origins, writes, authorised calls and RSC alone`, () => {
      const w = loadWorker(scope);
      expect(w.handle({ url: 'https://api.example.com/api/v1/patients' })).not.toHaveBeenCalled();
      expect(w.handle({ url: `https://app.test${scope}api/v1/patients` })).not.toHaveBeenCalled();
      expect(w.handle({ url: p('patients?_rsc=abc') })).not.toHaveBeenCalled();
      expect(w.handle({ url: p('_next/static/chunks/a.js'), method: 'POST' })).not.toHaveBeenCalled();
      expect(w.handle({ url: p('_next/static/chunks/a.js'), headers: { Authorization: 'x' } })).not.toHaveBeenCalled();
      expect(w.handle({ url: p('patients/123') })).not.toHaveBeenCalled(); // a non-navigation request to a page path
      expect(w.put).not.toHaveBeenCalled();
    });

    it(`scope ${scope}: caches hashed static files and icons, once`, async () => {
      const w = loadWorker(scope);
      const respond = w.handle({ url: p('_next/static/chunks/a.js') });
      expect(respond).toHaveBeenCalledTimes(1);
      await respond.mock.calls[0][0];
      expect(w.put).toHaveBeenCalledTimes(1);
      expect(w.handle({ url: p('pwa/icon-512.png') })).toHaveBeenCalled();
      expect(w.handle({ url: p('brand/av-logo-mark.png') })).toHaveBeenCalled();
    });

    it(`scope ${scope}: page navigation goes to the network and is never stored`, async () => {
      const w = loadWorker(scope);
      const respond = w.handle({ url: p('patients'), mode: 'navigate' });
      expect(respond).toHaveBeenCalledTimes(1);
      await respond.mock.calls[0][0];
      expect(w.fetchMock).toHaveBeenCalled();
      expect(w.put).not.toHaveBeenCalled();
    });
  }

  it('hub scope ignores navigations to other tools, and offline falls back to the offline page only', async () => {
    const w = loadWorker('/crm/');
    expect(w.handle({ url: 'https://app.test/posture/session', mode: 'navigate' })).not.toHaveBeenCalled();
    w.fetchMock.mockRejectedValueOnce(new Error('offline'));
    w.sandbox.caches.match = vi.fn(async (url: string) => (url === '/crm/offline.html' ? ('OFFLINE_PAGE' as unknown) : undefined)) as never;
    const respond = w.handle({ url: 'https://app.test/crm/dashboard', mode: 'navigate' });
    expect(await respond.mock.calls[0][0]).toBe('OFFLINE_PAGE');
  });

  it('ships the offline page the worker asks for', () => {
    expect(readFileSync(join(PUBLIC, 'offline.html'), 'utf8')).toContain('You are offline');
  });
});
