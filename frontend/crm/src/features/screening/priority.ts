/**
 * Lane OWNER-ACCESS: people the clinic should call today, from
 * GET /psychosocial/priority (screening.view). Only the patient, the time and a
 * link: nothing about the question, the answer or the score.
 */
import { useQuery } from '@tanstack/react-query';
import { apiClient } from '../../lib/api-client';

export const PRIORITY_PRODUCT = 'psycho-social-screening';
export const PRIORITY_REFRESH_MS = 5 * 60 * 1000;

export const PRIORITY_TEXT = {
  title: 'Please contact today',
  dashboard: 'These patients gave an answer that needs a personal call today.',
  patient: 'This patient gave an answer that needs a personal call today.',
  open: 'Open screening',
} as const;

export interface PriorityItem {
  session_id: string;
  patient_id: string;
  patient_name: string;
  activity_at: string;
}

/**
 * Whether the list may be asked for. Reads the loaded capabilities of the store
 * directly (hasCapability does not know screening keys). Before /auth/me has
 * loaded (no screening.view key yet), before the plan is known, and for front
 * desk: no.
 */
export function canSeePriority(
  role: string | null | undefined,
  capabilities: Record<string, string>,
  enabledProducts: Set<string> | null | undefined,
): boolean {
  if (!role || role === 'front_desk') return false;
  const scope = capabilities['screening.view'];
  if (scope !== 'own' && scope !== 'all') return false;
  return !!enabledProducts && enabledProducts.has(PRIORITY_PRODUCT);
}

export function usePriorityContacts(enabled: boolean) {
  return useQuery<PriorityItem[]>({
    queryKey: ['screening', 'priority'],
    enabled,
    retry: false,
    refetchOnWindowFocus: true,
    refetchInterval: enabled ? PRIORITY_REFRESH_MS : false,
    queryFn: async () => {
      const res = await apiClient.get('/psychosocial/priority');
      const rows = res.data?.data;
      return Array.isArray(rows) ? (rows as PriorityItem[]) : [];
    },
  });
}

/** "30 Dec, 06:00 PM", India time. */
export function formatPriorityTime(iso: string): string {
  const at = new Date(iso);
  const timeZone = 'Asia/Kolkata';
  const day = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', timeZone }).format(at);
  const time = new Intl.DateTimeFormat('en-US', { hour: '2-digit', minute: '2-digit', hour12: true, timeZone }).format(at);
  return `${day}, ${time}`;
}
