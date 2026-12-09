import { safeHubNext } from './hub';

/**
 * Where a person was heading when they signed in (hub mode: ?next=/posture/...
 * or /screening/..., with the patient and the way back inside it).
 *
 * A new staff member signs in with a temporary password and must choose their
 * own first (D-045). That screen is in the CRM, so the tool address is kept for
 * the length of that step and opened afterwards, instead of being lost.
 */
const KEY = 'av.after-password-change';

export function afterLogin(opts: { forced: boolean; hubMode: boolean; next: string | null }): {
  goTo: string | null;
  remember: string | null;
} {
  const next = opts.hubMode ? safeHubNext(opts.next) : null;
  if (opts.forced) return { goTo: null, remember: next };
  return { goTo: next, remember: null };
}

export function rememberDestination(value: string | null): void {
  try {
    if (value) window.sessionStorage.setItem(KEY, value);
    else window.sessionStorage.removeItem(KEY);
  } catch {
    // storage blocked: the person lands on the CRM home, as before
  }
}

/** The kept address, once. Anything that is not a path inside the hub is dropped. */
export function takeDestination(): string | null {
  try {
    const value = window.sessionStorage.getItem(KEY);
    window.sessionStorage.removeItem(KEY);
    return safeHubNext(value);
  } catch {
    return null;
  }
}
