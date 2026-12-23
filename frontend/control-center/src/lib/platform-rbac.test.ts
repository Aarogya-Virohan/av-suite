import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import { PLATFORM_PERMISSIONS, ROLE_PERMISSIONS, roleHas } from './platform-rbac';

const BACKEND = fileURLToPath(new URL('../../../../backend/app/core/platform_rbac.py', import.meta.url));

describe('permission mirror', () => {
  it('holds exactly the permissions of the backend', () => {
    const registry = /PLATFORM_PERMISSION_REGISTRY = frozenset\(\{([\s\S]*?)\}\)/.exec(readFileSync(BACKEND, 'utf8'))?.[1] ?? '';
    const names = [...registry.matchAll(/"([^"]+)"/g)].map((m) => m[1]);
    expect(names.length).toBeGreaterThan(0);
    expect([...PLATFORM_PERMISSIONS].sort()).toEqual(names.sort());
  });

  it('lets Support look at the marketplace, not change it', () => {
    expect(roleHas('owner', 'platform.store.manage')).toBe(true);
    expect(roleHas('support', 'platform.store.read')).toBe(true);
    expect(roleHas('support', 'platform.store.manage')).toBe(false);
    expect(ROLE_PERMISSIONS.support.every((p) => p.endsWith('.read'))).toBe(true);
  });
});
