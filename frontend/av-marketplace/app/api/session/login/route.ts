import { cookies } from 'next/headers';
import { getBackendApiUrl, privateJson, readJson } from '../../../../lib/server/backend';
import { isSameOrigin, SESSION_COOKIE_NAME, sessionCookie, tokenSecondsLeft } from '../../../../lib/server/session';
import { isRecord } from '../../../../lib/values';

/** Keeps a token the browser got from the API in an httpOnly cookie. */
export async function POST(request: Request) {
  if (!isSameOrigin(request)) return privateJson({ detail: 'Not allowed.' }, 403);
  const body: unknown = await request.json().catch(() => null);
  const token = isRecord(body) && typeof body.token === 'string' ? body.token : '';
  if (tokenSecondsLeft(token) === null) return privateJson({ detail: 'Please sign in again.' }, 401);

  let answer: Response;
  try {
    answer = await fetch(getBackendApiUrl('me'), {
      headers: { Authorization: `Bearer ${token}`, Accept: 'application/json' },
      cache: 'no-store',
      signal: AbortSignal.timeout(8000),
    });
  } catch {
    return privateJson({ detail: 'Not available right now.' }, 503);
  }
  if (answer.status !== 200) {
    // A 403 carries the reason (for example a password that has to be changed first).
    if (answer.status === 403) return privateJson(await readJson(answer), 403);
    return answer.status === 401 ? privateJson({ detail: 'Please sign in again.' }, 401) : privateJson({ detail: 'Not available right now.' }, 503);
  }

  const maxAge = tokenSecondsLeft(token);
  if (maxAge === null) return privateJson({ detail: 'Please sign in again.' }, 401);
  (await cookies()).set(SESSION_COOKIE_NAME, token, { ...sessionCookie, maxAge });
  return privateJson({ data: { authenticated: true } });
}
