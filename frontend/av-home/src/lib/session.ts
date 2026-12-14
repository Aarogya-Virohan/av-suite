/**
 * Session keys shared with every AV Suite tool (same names as
 * frontend/crm/src/lib/auth.ts). On the hub origin one sign-in here opens
 * CRM, Posture, Exercise Library and Psychosocial without a second login.
 */
const TOKEN_KEY = 'token';
const EMAIL_KEY = 'userEmail';

export function getToken(): string | null {
  if (typeof window === 'undefined') return null;
  try {
    return window.localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function saveSession(token: string, email: string): void {
  try {
    window.localStorage.setItem(TOKEN_KEY, token);
    window.localStorage.setItem(EMAIL_KEY, email);
  } catch {
    // storage blocked: the session lasts for this page only
  }
}

export function clearSession(): void {
  try {
    window.localStorage.removeItem(TOKEN_KEY);
    window.localStorage.removeItem(EMAIL_KEY);
  } catch {
    // storage blocked: nothing to clear
  }
}

/** True when the token is missing, unreadable or past its exp. */
export function tokenExpired(token: string | null, nowSeconds = Math.floor(Date.now() / 1000)): boolean {
  if (!token) return true;
  try {
    const part = token.split('.')[1];
    if (!part) return true;
    const json = atob(part.replace(/-/g, '+').replace(/_/g, '/'));
    const exp = (JSON.parse(json) as { exp?: number }).exp;
    return typeof exp !== 'number' || exp < nowSeconds;
  } catch {
    return true;
  }
}
