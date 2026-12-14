import { describe, expect, it } from 'vitest';
import {
  groupCatalog,
  launcherTools,
  visibleBlocks,
  type CatalogItem,
  type InstalledItem,
  type PlatformContext,
} from './products';

function item(key: string, over: Partial<CatalogItem> = {}): CatalogItem {
  return {
    product_key: key,
    name: key,
    description: null,
    allowed_workspace_types: ['clinic'],
    workspace_eligible: true,
    installed: false,
    enabled: false,
    ...over,
  };
}

function inst(key: string, is_effective = true): InstalledItem {
  return { product_key: key, name: key, status: 'active', source: 'direct', valid_from: null, valid_until: null, is_effective };
}

function ctx(products: string[], caps: string[]): PlatformContext {
  return {
    user: { id: 'u', email: 'a@b.in', name: 'A', role: 'admin', must_change_password: false },
    workspaces: [],
    active_workspace: { id: 'c', name: 'Clinic', type: 'clinic', role: 'admin' },
    active_products: products.map((key) => ({ key, name: key, description: null, status: 'active' })),
    capabilities: caps,
  };
}

describe('groupCatalog', () => {
  it('puts CRM under clinic management and the rest under clinical tools, sorted by name', () => {
    const g = groupCatalog([item('posture-tool', { name: 'Posture Tool' }), item('crm', { name: 'CRM' }), item('exercise-library', { name: 'Exercise Library' })]);
    expect(g.management.map((i) => i.product_key)).toEqual(['crm']);
    expect(g.clinical.map((i) => i.product_key)).toEqual(['exercise-library', 'posture-tool']);
  });

  it('hides products this clinic type cannot use', () => {
    const g = groupCatalog([item('crm', { workspace_eligible: false }), item('posture-tool')]);
    expect(g.management).toEqual([]);
    expect(g.clinical).toHaveLength(1);
  });

  it('handles an empty catalog', () => {
    expect(groupCatalog([])).toEqual({ clinical: [], management: [] });
  });
});

describe('launcherTools', () => {
  const allCaps = ['leads.read', 'exercises.read', 'posture.read', 'screening.read'];

  it('shows a card only for tools the clinic has', () => {
    const tools = launcherTools(ctx(['crm', 'posture-tool'], allCaps), [inst('crm'), inst('posture-tool')]);
    expect(tools.map((t) => t.key)).toEqual(['crm', 'posture']);
  });

  it('needs the entitlement to be in effect', () => {
    const tools = launcherTools(ctx(['crm', 'posture-tool'], allCaps), [inst('crm'), inst('posture-tool', false)]);
    expect(tools.map((t) => t.key)).toEqual(['crm']);
  });

  it('needs the product in the platform context too', () => {
    const tools = launcherTools(ctx(['crm'], allCaps), [inst('crm'), inst('posture-tool')]);
    expect(tools.map((t) => t.key)).toEqual(['crm']);
  });

  it('opens one Exercise Library card for either exercise product', () => {
    const tools = launcherTools(ctx(['exercise-prescription'], ['prescriptions.read']), [inst('exercise-prescription')]);
    expect(tools.map((t) => t.key)).toEqual(['exercises']);
  });

  it('hides a tool the person has no access to', () => {
    const tools = launcherTools(ctx(['crm', 'psycho-social-screening'], ['leads.read']), [inst('crm'), inst('psycho-social-screening')]);
    expect(tools.map((t) => t.key)).toEqual(['crm']);
  });

  it('shows no card for a product without a tool yet', () => {
    const tools = launcherTools(ctx(['clinical-decision-support'], allCaps), [inst('clinical-decision-support')]);
    expect(tools).toEqual([]);
  });
});

describe('visibleBlocks', () => {
  it('shows a block only when all its products are in the catalog', () => {
    const items = [item('crm'), item('exercise-library'), item('exercise-prescription')];
    expect(visibleBlocks(items).map((b) => b.block.key)).toEqual(['clinic-starter']);
  });

  it('marks a block as owned when every product is enabled', () => {
    const items = ['crm', 'exercise-library', 'exercise-prescription'].map((k) => item(k, { installed: true, enabled: true }));
    expect(visibleBlocks(items)[0].allEnabled).toBe(true);
  });
});
