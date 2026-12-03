import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

async function load(basePath = '/posture') {
  vi.resetModules();
  vi.stubEnv('NEXT_PUBLIC_BASE_PATH', basePath);
  return import('./return-target');
}

function fakeWindow(search: string, store: Record<string, string> = {}) {
  const storage = {
    getItem: (k: string) => (k in store ? store[k] : null),
    setItem: (k: string, v: string) => {
      store[k] = v;
    },
    removeItem: (k: string) => {
      delete store[k];
    },
  };
  vi.stubGlobal('window', { location: { search }, sessionStorage: storage });
  return store;
}

beforeEach(() => vi.unstubAllEnvs());
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe('safeCrmReturn', () => {
  it('accepts /crm paths', async () => {
    const { safeCrmReturn } = await load();
    expect(safeCrmReturn('/crm')).toBe('/crm');
    expect(safeCrmReturn('/crm/patients/abc')).toBe('/crm/patients/abc');
    expect(safeCrmReturn('/crm/patients?tab=notes')).toBe('/crm/patients?tab=notes');
  });

  it.each([
    null,
    undefined,
    '',
    'https://evil.example/crm',
    '//evil.example',
    '/\\evil.example',
    '/posture/analyze',
    '/exercises',
    '/crmx/patients',
    '/crm/../posture',
    '/crm/%2e%2e/posture'.replace('%2e%2e', '..'),
    '/crm/login',
    '/crm/login?next=/crm',
    '/crm/patients\\x',
    '/crm/a\nb',
  ])('rejects %j', async (value) => {
    const { safeCrmReturn } = await load();
    expect(safeCrmReturn(value as string | null | undefined)).toBeNull();
  });
});

describe('pickReturn', () => {
  it('prefers a valid ?return and remembers it', async () => {
    const { pickReturn } = await load();
    expect(pickReturn('?return=/crm/patients/1', '/crm/old')).toEqual({
      target: '/crm/patients/1',
      remember: '/crm/patients/1',
    });
  });

  it('falls back to the stored value, then to null', async () => {
    const { pickReturn } = await load();
    expect(pickReturn('', '/crm/patients/2')).toEqual({ target: '/crm/patients/2', remember: null });
    expect(pickReturn('?return=https://evil.example', '/crm/patients/2').target).toBe('/crm/patients/2');
    expect(pickReturn('?return=/posture', null).target).toBeNull();
    expect(pickReturn('', 'javascript:alert(1)').target).toBeNull();
  });
});

describe('resolveReturnTarget', () => {
  it('keeps the target across pages of the tool', async () => {
    const store = fakeWindow('?return=/crm/patients/7');
    const { resolveReturnTarget } = await load();
    expect(resolveReturnTarget()).toBe('/crm/patients/7');
    expect(Object.values(store)).toEqual(['/crm/patients/7']);

    fakeWindow('', store); // later page, no query
    expect(resolveReturnTarget()).toBe('/crm/patients/7');
  });

  it('forgets the target after leaving', async () => {
    const store = fakeWindow('?return=/crm/patients/7');
    const { resolveReturnTarget, forgetReturnTarget } = await load();
    resolveReturnTarget();
    forgetReturnTarget();
    expect(Object.keys(store)).toHaveLength(0);
  });

  it('ignores ?return outside hub mode (no base path)', async () => {
    fakeWindow('?return=/crm/patients/7');
    const { resolveReturnTarget } = await load('');
    expect(resolveReturnTarget()).toBeNull();
  });

  it('survives blocked storage', async () => {
    vi.stubGlobal('window', {
      location: { search: '?return=/crm/patients/9' },
      get sessionStorage(): never {
        throw new Error('blocked');
      },
    });
    const { resolveReturnTarget } = await load();
    expect(resolveReturnTarget()).toBe('/crm/patients/9');
  });
});
