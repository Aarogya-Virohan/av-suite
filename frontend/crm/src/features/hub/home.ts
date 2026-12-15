import { TOOLS, visibleToolState, type ToolDef } from './tools';
import { toolUrl } from '../../lib/hub';

/**
 * App Home (launcher). Pure functions only: the tool state rules stay in
 * tools.ts, this file combines them for the /home page, the sign-in landing
 * and the sidebar.
 *
 * Unknown entitlement (null / undefined, e.g. the request failed) never
 * blocks and never redirects, same rule as toolState().
 */

export interface HomeTile {
  key: string;
  label: string;
  description: string;
  state: 'open' | 'no-access';
  /** In-app path (CRM) or the tool address. Empty when state is "no-access". */
  href: string;
  /** true: another app, open with a normal link (full page load). */
  external: boolean;
}

const CRM_TILE = {
  key: 'crm',
  label: 'Clinic CRM',
  description: 'Patients, appointments, leads and billing',
  href: '/dashboard',
} as const;

const TOOL_DESCRIPTION: Record<ToolDef['key'], string> = {
  exercises: 'Build exercise plans for your patients',
  posture: 'Check posture from photos',
  screening: 'Send questionnaires and see the results',
};

/** Product keys the clinic never sees in "Add tools" (same list as the public catalog). */
export const HIDDEN_PRODUCT_KEYS: ReadonlySet<string> = new Set(['exercise-prescription', 'clinical-decision-support']);

/** CRM pages that need the CRM product (backend CRM_CAPABILITY_PREFIXES). */
const CRM_ONLY_MODULES: ReadonlySet<string> = new Set([
  'dashboard',
  'appointments',
  'leads',
  'billing',
  'analytics',
  'recycleBin',
]);

/** True only when the clinic's products are known and CRM is not one of them. */
export function crmKnownMissing(enabledProducts: Set<string> | null | undefined): boolean {
  return !!enabledProducts && !enabledProducts.has('crm');
}

/** Where a person lands after sign-in. "/home" only when CRM is known to be missing. */
export function landingPath(enabledProducts: Set<string> | null | undefined): '/home' | '/dashboard' {
  return crmKnownMissing(enabledProducts) ? '/home' : '/dashboard';
}

/** Sidebar: hide a CRM-only page when CRM is known to be missing. */
export function crmOnlyNavHidden(moduleKey: string, enabledProducts: Set<string> | null | undefined): boolean {
  return CRM_ONLY_MODULES.has(moduleKey) && crmKnownMissing(enabledProducts);
}

/**
 * The tiles of the launcher: CRM first, then the clinical tools. A tool the
 * plan does not include is left out; one the person has no access to is
 * shown disabled.
 */
export function homeTiles(
  enabledProducts: Set<string> | null | undefined,
  capabilities: Record<string, string>,
): HomeTile[] {
  const tiles: HomeTile[] = [];
  if (!crmKnownMissing(enabledProducts)) {
    tiles.push({ ...CRM_TILE, state: 'open', external: false });
  }
  for (const tool of TOOLS) {
    const state = visibleToolState(tool, enabledProducts, capabilities);
    if (!state) continue;
    tiles.push({
      key: tool.key,
      label: tool.label,
      description: TOOL_DESCRIPTION[tool.key],
      state: state.kind,
      href: state.kind === 'open' ? state.href : toolUrl(tool.key) ?? '',
      external: true,
    });
  }
  return tiles;
}

export interface CatalogRow {
  product_key: string;
  name: string;
  description?: string | null;
  workspace_eligible: boolean;
  enabled: boolean;
}

export interface AddableProduct {
  product_key: string;
  name: string;
  description: string;
}

/** Products the clinic could have but does not: eligible, not enabled, not hidden. */
export function addableProducts(rows: CatalogRow[] | null | undefined): AddableProduct[] {
  return (rows ?? [])
    .filter((r) => r.workspace_eligible && !r.enabled && !HIDDEN_PRODUCT_KEYS.has(r.product_key))
    .map((r) => ({ product_key: r.product_key, name: r.name, description: r.description ?? '' }));
}
