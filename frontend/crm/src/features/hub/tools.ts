import { useQuery } from '@tanstack/react-query';
import { apiClient } from '../../lib/api-client';
import { BASE_PATH, HUB_MODE, toolUrl, type ToolKey } from '../../lib/hub';

/**
 * D1: the one place that names the tools. Every label in the CRM (sidebar,
 * patient page, Tool Access, Permissions) comes from here. "AI" is not part of
 * any name.
 */
/**
 * HUB-3: the clinical tools in the CRM launcher. A tool is usable when the
 * clinic has the product enabled (entitlement) AND the user has the tool's
 * capability. /auth/me capabilities are role/override scopes only, they do
 * not include the entitlement, so both are needed.
 */
export interface ToolDef {
  key: Exclude<ToolKey, 'crm'>;
  label: string;
  product: string;
  /** Any of these with scope own/all lets the user open the tool. */
  capabilities: string[];
}

export const TOOLS: ToolDef[] = [
  { key: 'exercises', label: 'Exercise Library', product: 'exercise-library', capabilities: ['exercises.view'] },
  { key: 'posture', label: 'Posture Analysis', product: 'posture-tool', capabilities: ['posture.view'] },
  {
    key: 'screening',
    label: 'Psychosocial Screening',
    product: 'psycho-social-screening',
    capabilities: ['screening.assign', 'screening.view'],
  },
];

export type ToolState =
  | { kind: 'open'; href: string }
  | { kind: 'not-in-plan' }
  | { kind: 'no-access' }
  | { kind: 'unavailable' };

export interface InstalledProduct {
  product_key: string;
  status: string;
  /** U4: enabled AND inside valid_from / valid_until (backend active_entitlement_clause). */
  is_effective?: boolean;
}

/**
 * Product keys the clinic can use right now. Only is_effective counts: a row
 * that is "enabled" but expired or not yet valid is not in the plan.
 */
export function effectiveProductKeys(rows: InstalledProduct[]): Set<string> {
  return new Set(rows.filter((r) => r.is_effective === true).map((r) => r.product_key));
}

/** Enabled product keys of the active clinic, or null while unknown. */
export function useEnabledProducts(enabled: boolean) {
  return useQuery({
    queryKey: ['hub', 'enabled-products'],
    enabled,
    staleTime: 5 * 60 * 1000,
    retry: 1,
    queryFn: async (): Promise<Set<string>> => {
      const res = await apiClient.get('/marketplace/installed');
      const rows = (res.data?.data ?? res.data ?? []) as InstalledProduct[];
      return effectiveProductKeys(rows);
    },
  });
}

export function toolState(
  tool: ToolDef,
  enabledProducts: Set<string> | null | undefined,
  capabilities: Record<string, string>,
): ToolState {
  const href = toolUrl(tool.key);
  if (!href) return { kind: 'unavailable' };
  // Unknown entitlement (request failed): do not block; the tool itself
  // still checks the entitlement on every API call.
  if (enabledProducts && !enabledProducts.has(tool.product)) return { kind: 'not-in-plan' };
  const allowed = tool.capabilities.some((c) => {
    const scope = capabilities[c];
    return scope === 'own' || scope === 'all';
  });
  if (!allowed) return { kind: 'no-access' };
  return { kind: 'open', href };
}

/**
 * D5/D6: a tool the plan does not include (or that has no address in this build)
 * is hidden, so nothing about plans shows. Returns null for those; otherwise
 * "open" or "no-access" (shown disabled with TOOL_STATE_TEXT['no-access']).
 */
export function visibleToolState(
  tool: ToolDef,
  enabledProducts: Set<string> | null | undefined,
  capabilities: Record<string, string>,
): Extract<ToolState, { kind: 'open' | 'no-access' }> | null {
  const state = toolState(tool, enabledProducts, capabilities);
  if (state.kind === 'not-in-plan' || state.kind === 'unavailable') return null;
  return state;
}

/**
 * Link of a tool from the patient page. Same window (no target). In hub mode the
 * tool gets ?return= so its "Back to CRM" comes back to this patient.
 */
export function toolLink(key: ToolDef['key'], patientId: string): string {
  const base = toolUrl(key) ?? '';
  const ret = HUB_MODE ? `return=${BASE_PATH}/patients/${patientId}` : '';
  const join = (url: string) => (ret ? `${url}${url.includes('?') ? '&' : '?'}${ret}` : url);
  if (key === 'posture') return join(`${base}/analyze?patient_id=${patientId}`);
  if (key === 'screening') return join(`${base}/patients/${patientId}`);
  if (key === 'exercises') return join(`${base}?patient_id=${encodeURIComponent(patientId)}`);
  return join(base);
}

export const TOOL_STATE_TEXT = {
  'no-access': 'Ask your admin for access',
} as const;
