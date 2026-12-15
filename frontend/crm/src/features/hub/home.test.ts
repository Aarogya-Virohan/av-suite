import { afterEach, describe, expect, it, vi } from 'vitest';

async function load(env: Record<string, string> = { NEXT_PUBLIC_BASE_PATH: '/crm' }) {
  vi.resetModules();
  for (const [k, v] of Object.entries(env)) vi.stubEnv(k, v);
  return import('./home');
}

afterEach(() => vi.unstubAllEnvs());

const ALL = new Set(['crm', 'exercise-library', 'posture-tool', 'psycho-social-screening']);
const CAPS = { 'exercises.view': 'all', 'posture.view': 'all', 'screening.view': 'all' };

describe('homeTiles', () => {
  it('clinic with every tool: CRM first, then the three tools, all open', async () => {
    const { homeTiles } = await load();
    const tiles = homeTiles(ALL, CAPS);
    expect(tiles.map((t) => t.key)).toEqual(['crm', 'exercises', 'posture', 'screening']);
    expect(tiles.every((t) => t.state === 'open')).toBe(true);
    expect(tiles[0]).toMatchObject({ href: '/dashboard', external: false });
    expect(tiles[2]).toMatchObject({ href: '/posture', external: true });
  });

  it('CRM not in plan: no CRM tile; tools not in plan are hidden', async () => {
    const { homeTiles } = await load();
    const tiles = homeTiles(new Set(['posture-tool']), CAPS);
    expect(tiles.map((t) => t.key)).toEqual(['posture']);
  });

  it('tool in plan without capability: shown, no access, no link', async () => {
    const { homeTiles } = await load();
    const tiles = homeTiles(ALL, { ...CAPS, 'exercises.view': 'none' });
    const ex = tiles.find((t) => t.key === 'exercises')!;
    expect(ex.state).toBe('no-access');
    expect(tiles.find((t) => t.key === 'posture')!.state).toBe('open');
  });

  it('unknown entitlement does not hide anything', async () => {
    const { homeTiles } = await load();
    expect(homeTiles(null, CAPS).map((t) => t.key)).toEqual(['crm', 'exercises', 'posture', 'screening']);
    expect(homeTiles(undefined, CAPS)).toHaveLength(4);
  });

  it('standalone build without a tool address leaves the tool out', async () => {
    const { homeTiles } = await load({ NEXT_PUBLIC_BASE_PATH: '' });
    expect(homeTiles(ALL, CAPS).map((t) => t.key)).toEqual(['crm']);
  });
});

describe('addableProducts', () => {
  const row = (product_key: string, over: Partial<{ workspace_eligible: boolean; enabled: boolean }> = {}) => ({
    product_key,
    name: product_key,
    description: null,
    workspace_eligible: true,
    enabled: false,
    ...over,
  });

  it('keeps eligible and not enabled only', async () => {
    const { addableProducts } = await load();
    const out = addableProducts([
      row('posture-tool'),
      row('exercise-library', { enabled: true }),
      row('psycho-social-screening', { workspace_eligible: false }),
    ]);
    expect(out.map((p) => p.product_key)).toEqual(['posture-tool']);
    expect(out[0].description).toBe('');
  });

  it('never lists the hidden products', async () => {
    const { addableProducts } = await load();
    expect(addableProducts([row('exercise-prescription'), row('clinical-decision-support')])).toEqual([]);
  });

  it('handles missing rows', async () => {
    const { addableProducts } = await load();
    expect(addableProducts(null)).toEqual([]);
    expect(addableProducts(undefined)).toEqual([]);
  });
});

describe('landingPath', () => {
  it('/home only when the products are known and CRM is missing', async () => {
    const { landingPath } = await load();
    expect(landingPath(new Set(['posture-tool']))).toBe('/home');
    expect(landingPath(new Set())).toBe('/home');
    expect(landingPath(ALL)).toBe('/dashboard');
    expect(landingPath(null)).toBe('/dashboard');
    expect(landingPath(undefined)).toBe('/dashboard');
  });
});

describe('crmOnlyNavHidden', () => {
  it('hides the six CRM-only pages when CRM is missing, keeps platform pages', async () => {
    const { crmOnlyNavHidden } = await load();
    const noCrm = new Set(['posture-tool']);
    for (const k of ['dashboard', 'appointments', 'leads', 'billing', 'analytics', 'recycleBin']) {
      expect(crmOnlyNavHidden(k, noCrm)).toBe(true);
    }
    for (const k of ['patients', 'therapists', 'settings']) expect(crmOnlyNavHidden(k, noCrm)).toBe(false);
  });

  it('shows everything when CRM is in the plan or unknown', async () => {
    const { crmOnlyNavHidden } = await load();
    expect(crmOnlyNavHidden('billing', ALL)).toBe(false);
    expect(crmOnlyNavHidden('billing', null)).toBe(false);
    expect(crmOnlyNavHidden('billing', undefined)).toBe(false);
  });
});
