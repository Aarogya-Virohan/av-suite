import { apiClient } from '../../lib/api-client';

/** MAIL-a: forgot password by email link. */

/** May the sign-in page offer "Forgot password?". Any problem means no. */
export async function passwordResetAvailable(): Promise<boolean> {
  try {
    const res = await apiClient.get('/auth/password-reset/available');
    return (res.data?.data ?? res.data)?.available === true;
  } catch {
    return false;
  }
}

/** The token in "#token=...", or null. It is after the #, so no server ever sees it. */
export function tokenFromHash(hash: string): string | null {
  return new URLSearchParams(hash.replace(/^#/, '')).get('token') || null;
}

/** Read the token once and take it out of the address bar and the browser history. */
export function takeTokenFromAddress(): string | null {
  const token = tokenFromHash(window.location.hash);
  if (window.location.hash) {
    window.history.replaceState(window.history.state, '', `${window.location.pathname}${window.location.search}`);
  }
  return token;
}
