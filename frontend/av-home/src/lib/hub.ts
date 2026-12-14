/**
 * Where each tool opens. Hub mode (NEXT_PUBLIC_BASE_PATH set, served from
 * the hub origin): the tool paths of frontend/crm/src/lib/hub.ts. Otherwise
 * the absolute tool URLs from NEXT_PUBLIC_{CRM,POSTURE,EXERCISE,SCREENING}_APP_URL.
 */
export type ToolKey = 'crm' | 'exercises' | 'posture' | 'screening';

export const BASE_PATH = (process.env.NEXT_PUBLIC_BASE_PATH || '').replace(/\/+$/, '');
export const HUB_MODE = BASE_PATH !== '';

export const HUB_PATHS: Record<ToolKey, string> = {
  crm: '/crm',
  posture: '/posture',
  exercises: '/exercises',
  screening: '/screening',
};

// Literal reads so Next inlines them at build time.
const STANDALONE_URLS: Record<ToolKey, string | undefined> = {
  crm: process.env.NEXT_PUBLIC_CRM_APP_URL,
  posture: process.env.NEXT_PUBLIC_POSTURE_APP_URL,
  exercises: process.env.NEXT_PUBLIC_EXERCISE_APP_URL,
  screening: process.env.NEXT_PUBLIC_SCREENING_APP_URL,
};

export function asset(path: string): string {
  return `${BASE_PATH}${path}`;
}

export function toolUrl(key: ToolKey, hubMode = HUB_MODE, urls = STANDALONE_URLS): string | null {
  if (hubMode) return HUB_PATHS[key];
  const url = urls[key];
  return url ? url.replace(/\/+$/, '') : null;
}
