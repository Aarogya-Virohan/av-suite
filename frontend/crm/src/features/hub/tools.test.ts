import { afterEach, describe, expect, it, vi } from 'vitest';

async function load(env: Record<string, string>) {
  vi.resetModules();
  for (const [k, v] of Object.entries(env)) vi.stubEnv(k, v);
  return import('./tools');
}

afterEach(() => vi.unstubAllEnvs());

describe('toolState (HUB-3)', () => {
  it('hub mode: granted tool opens its hub path', async () => {
    const { TOOLS, toolState } = await load({ NEXT_PUBLIC_BASE_PATH: '/crm' });
    const posture = TOOLS.find((t) => t.key === 'posture')!;
    expect(toolState(posture, new Set(['posture-tool']), { 'posture.view': 'all' })).toEqual({ kind: 'open', href: '/posture' });
  });

  it('product not enabled = not in your plan, even with the capability', async () => {
    const { TOOLS, toolState } = await load({ NEXT_PUBLIC_BASE_PATH: '/crm' });
    const posture = TOOLS.find((t) => t.key === 'posture')!;
    expect(toolState(posture, new Set(['crm']), { 'posture.view': 'all' }).kind).toBe('not-in-plan');
  });

  it('product enabled but no capability = no access', async () => {
    const { TOOLS, toolState } = await load({ NEXT_PUBLIC_BASE_PATH: '/crm' });
    const posture = TOOLS.find((t) => t.key === 'posture')!;
    expect(toolState(posture, new Set(['posture-tool']), { 'posture.view': 'none' }).kind).toBe('no-access');
  });

  it('any one of the capabilities is enough; unknown entitlement does not block', async () => {
    const { TOOLS, toolState } = await load({ NEXT_PUBLIC_BASE_PATH: '/crm' });
    const screening = TOOLS.find((t) => t.key === 'screening')!;
    expect(toolState(screening, null, { 'screening.view': 'own' }).kind).toBe('open');
  });

  it('standalone without a tool URL = not available; with URL = that URL', async () => {
    const a = await load({ NEXT_PUBLIC_BASE_PATH: '' });
    const ex = a.TOOLS.find((t) => t.key === 'exercises')!;
    expect(a.toolState(ex, new Set(['exercise-library']), { 'exercises.view': 'all' }).kind).toBe('unavailable');
    const b = await load({ NEXT_PUBLIC_BASE_PATH: '', NEXT_PUBLIC_EXERCISE_APP_URL: 'https://el.example.app/' });
    const ex2 = b.TOOLS.find((t) => t.key === 'exercises')!;
    expect(b.toolState(ex2, new Set(['exercise-library']), { 'exercises.view': 'all' })).toEqual({
      kind: 'open',
      href: 'https://el.example.app',
    });
  });
});

describe('effectiveProductKeys (U4)', () => {
  it('only is_effective true counts; enabled but not effective = not in your plan', async () => {
    const { TOOLS, toolState, effectiveProductKeys } = await load({ NEXT_PUBLIC_BASE_PATH: '/crm' });
    const keys = effectiveProductKeys([
      { product_key: 'posture-tool', status: 'enabled', is_effective: false },
      { product_key: 'exercise-library', status: 'enabled', is_effective: true },
      { product_key: 'psycho-social-screening', status: 'disabled', is_effective: false },
      { product_key: 'crm', status: 'enabled' },
    ]);
    expect([...keys]).toEqual(['exercise-library']);
    const posture = TOOLS.find((t) => t.key === 'posture')!;
    expect(toolState(posture, keys, { 'posture.view': 'all' }).kind).toBe('not-in-plan');
    const ex = TOOLS.find((t) => t.key === 'exercises')!;
    expect(toolState(ex, keys, { 'exercises.view': 'all' }).kind).toBe('open');
  });
});

describe('visibleToolState (D5/D6)', () => {
  it('hides a tool that is not in the plan and one without an address; keeps the others', async () => {
    const { TOOLS, visibleToolState } = await load({ NEXT_PUBLIC_BASE_PATH: '/crm' });
    const posture = TOOLS.find((t) => t.key === 'posture')!;
    expect(visibleToolState(posture, new Set(['crm']), { 'posture.view': 'all' })).toBeNull();
    expect(visibleToolState(posture, new Set(['posture-tool']), { 'posture.view': 'none' })).toEqual({ kind: 'no-access' });
    expect(visibleToolState(posture, new Set(['posture-tool']), { 'posture.view': 'all' })).toEqual({ kind: 'open', href: '/posture' });
    const a = await load({ NEXT_PUBLIC_BASE_PATH: '' });
    const ex = a.TOOLS.find((t) => t.key === 'exercises')!;
    expect(a.visibleToolState(ex, new Set(['exercise-library']), { 'exercises.view': 'all' })).toBeNull();
  });

  it('the only state text left is the access one', async () => {
    const { TOOL_STATE_TEXT } = await load({ NEXT_PUBLIC_BASE_PATH: '/crm' });
    expect(TOOL_STATE_TEXT).toEqual({ 'no-access': 'Ask your admin for access' });
  });
});

describe('tool names (D1)', () => {
  it('one name per tool, no "AI"', async () => {
    const { TOOLS } = await load({ NEXT_PUBLIC_BASE_PATH: '/crm' });
    expect(TOOLS.map((t) => t.label)).toEqual(['Exercise Library', 'Posture Analysis', 'Psychosocial Screening']);
  });
});

describe('toolLink (patient page)', () => {
  it('hub mode: same window links with ?return= to this patient; EL opens with patient_id', async () => {
    const { toolLink } = await load({ NEXT_PUBLIC_BASE_PATH: '/crm' });
    expect(toolLink('exercises', 'p1')).toBe('/exercises?patient_id=p1&return=/crm/patients/p1');
    expect(toolLink('posture', 'p1')).toBe('/posture/analyze?patient_id=p1&return=/crm/patients/p1');
    expect(toolLink('screening', 'p1')).toBe('/screening/patients/p1?return=/crm/patients/p1');
  });
  it('standalone: no return parameter, EL still gets the patient', async () => {
    const { toolLink } = await load({
      NEXT_PUBLIC_BASE_PATH: '',
      NEXT_PUBLIC_EXERCISE_APP_URL: 'https://el.example.app/',
      NEXT_PUBLIC_POSTURE_APP_URL: 'https://po.example.app',
    });
    expect(toolLink('exercises', 'p1')).toBe('https://el.example.app?patient_id=p1');
    expect(toolLink('posture', 'p1')).toBe('https://po.example.app/analyze?patient_id=p1');
  });
});
