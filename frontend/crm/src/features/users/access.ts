/**
 * L-PERM: access areas and additional permissions. A clinic admin sees these
 * and the Tool access checkboxes, never single capabilities. The backend owns
 * what each item allows (app/core/access_areas.py).
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../../lib/api-client';
import { ROLE_LABEL } from '../../lib/workspaces';
import { USERS_QUERY_KEY } from './api';
import { TOOL_KEYS, type ToolKey, type ToolState, toolLabel } from './tools';

export type AccessState = 'on' | 'off' | 'partial';

export interface AccessItem {
  key: string;
  label: string;
  description: string;
  state: AccessState;
  available: boolean;
  note?: string | null;
  standard: boolean;
  /** Whether the person asking may switch it on (only the clinic owner gives an admin screening answers). */
  can_change?: boolean;
}

export interface AccessOptions {
  role: string;
  areas: AccessItem[];
  additional: AccessItem[];
}

export interface UserAccess extends AccessOptions {
  user_id: string;
  name: string;
  tools: ToolState;
  tools_available: ToolState;
  /** This user is the clinic owner. */
  is_owner?: boolean;
}

export interface AccessChange {
  label: string;
  before: AccessState;
  after: AccessState;
}

/** Only what the admin switched. Anything not here is left exactly as it is. */
export type AccessChanges = Record<string, boolean>;

export const SCREENING_ITEM = 'screening_answers';
export const SCREENING_TOOL: ToolKey = 'psycho-social-screening';
export const SCREENING_TOOL_NOTE = 'Switch on Psychosocial Screening under Tool access first.';
export const OWNER_GIVE_NOTE = 'Only the clinic owner can give this access.';
export const OWNER_ACCOUNT_NOTE = 'Only the clinic owner can change this account.';
export const STATE_LABEL: Record<AccessState, string> = { on: 'On', off: 'Off', partial: 'Partly on' };

export const roleLabel = (role: string | null | undefined) => ROLE_LABEL[role ?? ''] ?? 'Staff';

export interface ToolContext {
  role: string;
  /** Ticked now in the form. */
  tools: ToolKey[];
  /** Ticked when the form opened. */
  toolsBefore: ToolKey[];
  /** Clinic plan; a tool marked false does not exist for this clinic. */
  toolsAvailable?: ToolState;
  /** The whole form is read only (the clinic owner's account seen by someone else). */
  readOnly?: boolean;
}

export interface ItemView {
  item: AccessItem;
  state: AccessState;
  locked: boolean;
  note: string | null;
}

/** What one switch shows right now, including how the screening tool affects it. */
export function viewItem(item: AccessItem, changes: AccessChanges, ctx: ToolContext): ItemView {
  const changed = item.key in changes ? (changes[item.key] ? 'on' : 'off') : null;
  if (!item.available) return { item, state: 'off', locked: true, note: item.note ?? null };
  // Only the owner switches it on; switching it off stays possible while it is on.
  if (item.can_change === false && item.state !== 'on' && !ctx.readOnly) {
    return { item, state: item.state, locked: true, note: OWNER_GIVE_NOTE };
  }
  if (item.key === SCREENING_ITEM) {
    const ticked = ctx.tools.includes(SCREENING_TOOL);
    if (!ticked) return { item, state: 'off', locked: true, note: SCREENING_TOOL_NOTE };
    // A therapist gets the answers of every patient in the clinic with the tool itself.
    const comesWithTool = ctx.role === 'therapist' && !ctx.toolsBefore.includes(SCREENING_TOOL);
    return { item, state: changed ?? (comesWithTool ? 'on' : item.state), locked: false, note: null };
  }
  return { item, state: changed ?? item.state, locked: false, note: item.note ?? null };
}

/**
 * Areas that cannot do their work without Patients (LIVE-D20). Only a hint:
 * nothing is switched on or refused because of it.
 */
export const PATIENTS_ITEM = 'patients';
const NEEDS_PATIENTS: Record<string, string> = {
  appointments: 'Needs Patients. Without it no patient can be chosen when booking a visit.',
  billing: 'Needs Patients. Without it no patient can be chosen for an invoice.',
  clinical: 'Needs Patients. Without it the patient page, where the records are, does not open.',
};

/** The hint for one item as the form stands now; null when all is well. */
export function patientsHint(item: AccessItem, options: AccessOptions, changes: AccessChanges, ctx: ToolContext): string | null {
  const text = NEEDS_PATIENTS[item.key];
  const patients = options.areas.find((i) => i.key === PATIENTS_ITEM);
  if (!text || !patients) return null;
  if (viewItem(item, changes, ctx).state === 'off') return null;
  return viewItem(patients, changes, ctx).state === 'off' ? text : null;
}

export function visibleItems(items: AccessItem[], ctx: ToolContext): AccessItem[] {
  return items.filter((i) => i.key !== SCREENING_ITEM || ctx.toolsAvailable?.[SCREENING_TOOL] !== false);
}

/** The switched items to send; the screening switch means nothing without its tool. */
export function changesToSend(changes: AccessChanges, tools: ToolKey[]): AccessChanges {
  const out = { ...changes };
  if (!tools.includes(SCREENING_TOOL)) delete out[SCREENING_ITEM];
  return out;
}

export function setChange(changes: AccessChanges, item: AccessItem, on: boolean, isNewScreening: boolean): AccessChanges {
  const next = { ...changes };
  // Back to where it started = no change.
  if (!isNewScreening && item.state === (on ? 'on' : 'off')) delete next[item.key];
  else next[item.key] = on;
  return next;
}

export interface Summary {
  can: string[];
  cannot: string[];
}

export function summarise(options: AccessOptions, changes: AccessChanges, ctx: ToolContext): Summary {
  const can: string[] = [];
  const cannot: string[] = [];
  for (const item of visibleItems([...options.areas, ...options.additional], ctx)) {
    const { state } = viewItem(item, changes, ctx);
    if (state === 'off') cannot.push(item.label);
    else can.push(state === 'partial' ? `${item.label} (partly)` : item.label);
  }
  for (const key of TOOL_KEYS) {
    if (ctx.toolsAvailable?.[key] === false) continue;
    (ctx.tools.includes(key) ? can : cannot).push(toolLabel(key));
  }
  return { can, cannot };
}

const accessKey = (userId: string) => [...USERS_QUERY_KEY, userId, 'access'];

export function useAccessOptions(role: string, enabled = true) {
  return useQuery<AccessOptions>({
    queryKey: [...USERS_QUERY_KEY, 'access-options', role],
    queryFn: async () => {
      const res = await apiClient.get('/users/access-options', { params: { role } });
      const data = res.data?.data;
      if (!data || !Array.isArray(data.areas)) throw new Error('Could not load access options. Reload the page.');
      return data as AccessOptions;
    },
    enabled: enabled && !!role,
  });
}

export function useUserAccess(userId: string | null | undefined) {
  return useQuery<UserAccess>({
    queryKey: accessKey(userId ?? ''),
    queryFn: async () => {
      const res = await apiClient.get(`/users/${userId}/access`);
      const data = res.data?.data;
      if (!data || !Array.isArray(data.areas)) throw new Error('Could not load access. Reload the page.');
      return data as UserAccess;
    },
    enabled: !!userId,
  });
}

export function useSaveUserAccess() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ userId, access, tools }: { userId: string; access: AccessChanges; tools?: ToolKey[] }) => {
      const res = await apiClient.put(`/users/${userId}/access`, { access, ...(tools ? { tools } : {}) });
      return res.data?.data as UserAccess;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: USERS_QUERY_KEY }),
  });
}

export function useStandardAccessPreview(userId: string, enabled: boolean) {
  return useQuery<AccessChange[]>({
    queryKey: [...accessKey(userId), 'standard'],
    queryFn: async () => {
      const res = await apiClient.get(`/users/${userId}/access/standard`);
      const changes = res.data?.data?.changes;
      if (!Array.isArray(changes)) throw new Error('Could not load the standard access.');
      return changes as AccessChange[];
    },
    enabled: enabled && !!userId,
    gcTime: 0,
  });
}

export function useApplyStandardAccess() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (userId: string) => {
      const res = await apiClient.post(`/users/${userId}/access/standard`);
      return res.data?.data as UserAccess;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: USERS_QUERY_KEY }),
  });
}
