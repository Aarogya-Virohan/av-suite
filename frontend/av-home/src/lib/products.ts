/**
 * Products and tools.
 *
 * Product keys are the backend slugs (backend/app/core/products.py).
 * A tool is what a card opens; Exercise Library and Exercise Prescription
 * are two products inside one tool.
 */
import type { ToolKey } from './hub';

export interface CatalogItem {
  product_key: string;
  name: string;
  description: string | null;
  allowed_workspace_types: string[];
  workspace_eligible: boolean;
  installed: boolean;
  enabled: boolean;
}

export interface InstalledItem {
  product_key: string;
  name: string;
  status: string;
  source: string;
  valid_from: string | null;
  valid_until: string | null;
  is_effective: boolean;
}

export interface PlatformContext {
  user: { id: string; email: string; name: string; role: string; must_change_password: boolean };
  workspaces: { id: string; name: string; type: string; role: string }[];
  active_workspace: { id: string; name: string; type: string; role: string } | null;
  active_products: { key: string; name: string; description: string | null; status: string }[];
  capabilities: string[];
}

export interface ToolDef {
  key: ToolKey;
  name: string;
  blurb: string;
  productKeys: string[];
  /** Capability prefixes of the tool (backend/app/core/products.py). */
  capabilityPrefixes: string[];
}

const CRM_PREFIXES = [
  'leads.', 'appointments.', 'treatments.', 'assessments.', 'documents.', 'invoices.',
  'payments.', 'packages.', 'booking.', 'recyclebin.', 'analytics.',
];

export const TOOLS: ToolDef[] = [
  {
    key: 'crm',
    name: 'CRM',
    blurb: 'Patients, appointments and billing',
    productKeys: ['crm'],
    capabilityPrefixes: CRM_PREFIXES,
  },
  {
    key: 'exercises',
    name: 'Exercise Library',
    blurb: 'Exercises and home programmes',
    productKeys: ['exercise-library', 'exercise-prescription'],
    capabilityPrefixes: ['exercises.', 'prescriptions.'],
  },
  {
    key: 'posture',
    name: 'Posture',
    blurb: 'Posture assessment and reports',
    productKeys: ['posture-tool'],
    capabilityPrefixes: ['posture.'],
  },
  {
    key: 'screening',
    name: 'Psychosocial',
    blurb: 'Screening and follow-up',
    productKeys: ['psycho-social-screening'],
    capabilityPrefixes: ['screening.'],
  },
];

/**
 * Launcher: a card only for a tool the clinic has (active product in /me and
 * an effective entitlement in /marketplace/installed) and the signed-in
 * person can use (at least one capability of that tool).
 */
export function launcherTools(ctx: PlatformContext, installed: InstalledItem[]): ToolDef[] {
  const active = new Set(ctx.active_products.map((p) => p.key));
  const effective = new Set(installed.filter((i) => i.is_effective).map((i) => i.product_key));
  const caps = ctx.capabilities;
  return TOOLS.filter((tool) => {
    const owned = tool.productKeys.some((k) => active.has(k) && effective.has(k));
    if (!owned) return false;
    return caps.some((c) => tool.capabilityPrefixes.some((p) => c.startsWith(p)));
  });
}

/** Tool that opens a product, if one exists yet. */
export function toolForProduct(productKey: string): ToolDef | undefined {
  return TOOLS.find((t) => t.productKeys.includes(productKey));
}

/** Products listed under "Clinic management"; every other product is a clinical tool. */
export const CLINIC_MANAGEMENT_KEYS = ['crm'];

export interface CatalogGroups {
  clinical: CatalogItem[];
  management: CatalogItem[];
}

/** Marketplace sections. A product this clinic type cannot use is not shown (D5). */
export function groupCatalog(items: CatalogItem[]): CatalogGroups {
  const visible = items.filter((i) => i.workspace_eligible);
  const byName = (a: CatalogItem, b: CatalogItem) => a.name.localeCompare(b.name);
  return {
    clinical: visible.filter((i) => !CLINIC_MANAGEMENT_KEYS.includes(i.product_key)).sort(byName),
    management: visible.filter((i) => CLINIC_MANAGEMENT_KEYS.includes(i.product_key)).sort(byName),
  };
}

/** Ready-made sets of tools shown on top of the marketplace. */
export interface ToolBlock {
  key: string;
  title: string;
  blurb: string;
  productKeys: string[];
}

export const TOOL_BLOCKS: ToolBlock[] = [
  {
    key: 'clinic-starter',
    title: 'Clinic starter',
    blurb: 'Run the clinic and give patients their home exercises.',
    productKeys: ['crm', 'exercise-library', 'exercise-prescription'],
  },
  {
    key: 'complete-care',
    title: 'Complete care',
    blurb: 'Every clinical tool together with the clinic CRM.',
    productKeys: ['crm', 'exercise-library', 'exercise-prescription', 'posture-tool', 'psycho-social-screening'],
  },
];

export interface BlockView {
  block: ToolBlock;
  products: CatalogItem[];
  allEnabled: boolean;
}

/** A block shows only when every product in it is in the catalog for this clinic. */
export function visibleBlocks(items: CatalogItem[], blocks: ToolBlock[] = TOOL_BLOCKS): BlockView[] {
  const eligible = new Map(items.filter((i) => i.workspace_eligible).map((i) => [i.product_key, i]));
  const out: BlockView[] = [];
  for (const block of blocks) {
    const products = block.productKeys.map((k) => eligible.get(k)).filter((p): p is CatalogItem => !!p);
    if (products.length !== block.productKeys.length) continue;
    out.push({ block, products, allEnabled: products.every((p) => p.enabled) });
  }
  return out;
}

/**
 * Price and payment slot. Founders share prices later; until a product has
 * an entry here the card shows no price and no payment button.
 */
export interface PriceInfo {
  label: string;
  period?: string;
}
export const PRICES: Record<string, PriceInfo | undefined> = {};
