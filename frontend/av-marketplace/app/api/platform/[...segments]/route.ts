import { cookies } from 'next/headers';
import { getBackendApiUrl, privateJson, readJson } from '../../../../lib/server/backend';
import { SESSION_COOKIE_NAME, sessionCookie } from '../../../../lib/server/session';

// The only paths /account reads. true = a 401 there means the sign-in has ended.
// subscriptions/mine can answer 401 while it does not exist yet: that must not sign anyone out.
const ALLOWED = new Map([['me', true], ['marketplace/installed', true], ['subscriptions/mine', false]]);

export async function GET(_request: Request, { params }: { params: Promise<{ segments: string[] }> }) {
  const path = (await params).segments.join('/');
  const endsSession = ALLOWED.get(path);
  if (endsSession === undefined) return privateJson({ detail: 'Not found.' }, 404);

  const jar = await cookies();
  const session = jar.get(SESSION_COOKIE_NAME)?.value;
  if (!session) return privateJson({ detail: 'Please sign in.' }, 401);

  try {
    const response = await fetch(getBackendApiUrl(path), {
      headers: { Authorization: `Bearer ${session}`, Accept: 'application/json' },
      cache: 'no-store',
      signal: AbortSignal.timeout(8000),
    });
    const payload = await readJson(response);
    if (response.status >= 500) return privateJson({ detail: 'Not available right now.' }, 503);
    if (response.status === 401 && endsSession) jar.set(SESSION_COOKIE_NAME, '', { ...sessionCookie, maxAge: 0 });
    return privateJson(payload, response.status);
  } catch {
    return privateJson({ detail: 'Not available right now.' }, 503);
  }
}
