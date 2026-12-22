import { isRecord } from '../values';

export const SESSION_COOKIE_NAME = 'av_platform_session';

export const sessionCookie = {
  httpOnly: true,
  secure: process.env.NODE_ENV === 'production',
  sameSite: 'lax',
  path: '/',
} as const;

/** True only for a request that a page of this website sent itself. */
export function isSameOrigin(request: Request): boolean {
  const site = request.headers.get('sec-fetch-site');
  if (site && site !== 'same-origin') return false;
  const origin = request.headers.get('origin');
  const host = request.headers.get('host');
  if (!origin || !host) return false;
  try { return new URL(origin).host === host; } catch { return false; }
}

/** Seconds until the token ends, or null when it has no usable end. The API checks the signature. */
export function tokenSecondsLeft(token: string, now = Date.now()): number | null {
  if (token.length > 3500 || !/^[\w-]+\.[\w-]+\.[\w-]+$/.test(token)) return null;
  try {
    const claims: unknown = JSON.parse(Buffer.from(token.split('.')[1], 'base64url').toString('utf8'));
    if (!isRecord(claims) || typeof claims.exp !== 'number') return null;
    const seconds = Math.floor(claims.exp - now / 1000);
    return seconds > 0 ? seconds : null;
  } catch {
    return null;
  }
}
