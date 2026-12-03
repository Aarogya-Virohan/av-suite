/**
 * Where "Back to CRM" goes (D4). Same file in exercise-library, posture-tool
 * and psychosocial; keep the copies identical (same copy pattern as hub.ts).
 *
 * The CRM opens a tool with ?return=/crm/patients/<id>. The value is checked
 * with safeHubNext() and must stay inside /crm. It is kept in sessionStorage
 * so it survives navigation inside the tool, and used by <BackToCrm>.
 * Without a valid value the link goes to the CRM home, toolUrl("crm").
 */
import { BASE_PATH, HUB_MODE, HUB_PATHS, safeHubNext } from './hub';

export const RETURN_PARAM = 'return';
const STORAGE_KEY = `av.crm-return:${BASE_PATH || 'standalone'}`;

/** A /crm path (home, a page or a page with a query) that is safe to navigate to, else null. */
export function safeCrmReturn(value: string | null | undefined): string | null {
  const next = safeHubNext(value);
  if (!next) return null;
  const crm = HUB_PATHS.crm;
  if (!(next === crm || next.startsWith(`${crm}/`) || next.startsWith(`${crm}?`))) return null;
  if (next.includes('\\') || /[\u0000-\u001f]/.test(next)) return null;
  if (/(^|\/)\.\.?(\/|\?|#|$)/.test(next.split('?')[0].split('#')[0])) return null;
  if (next === `${crm}/login` || next.startsWith(`${crm}/login/`) || next.startsWith(`${crm}/login?`)) return null;
  return next;
}

/** The ?return value of a query string, validated. */
export function returnFromSearch(search: string): string | null {
  return safeCrmReturn(new URLSearchParams(search).get(RETURN_PARAM));
}

/** Valid ?return first, then what was kept earlier in this tab, else null. */
export function pickReturn(search: string, stored: string | null): { target: string | null; remember: string | null } {
  const fromUrl = returnFromSearch(search);
  if (fromUrl) return { target: fromUrl, remember: fromUrl };
  return { target: safeCrmReturn(stored), remember: null };
}

/** Reads the return target in the browser (and remembers a new one). Hub builds only. */
export function resolveReturnTarget(): string | null {
  if (!HUB_MODE || typeof window === 'undefined') return null;
  let stored: string | null = null;
  try {
    stored = window.sessionStorage.getItem(STORAGE_KEY);
  } catch {
    // storage blocked: the URL value still works for this page
  }
  const { target, remember } = pickReturn(window.location.search, stored);
  if (remember) {
    try {
      window.sessionStorage.setItem(STORAGE_KEY, remember);
    } catch {
      // storage blocked
    }
  }
  return target;
}

/** Forget the kept target (the user is leaving the tool). */
export function forgetReturnTarget(): void {
  try {
    window.sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    // storage blocked
  }
}
