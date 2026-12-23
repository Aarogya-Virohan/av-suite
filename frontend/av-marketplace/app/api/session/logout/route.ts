import { cookies } from 'next/headers';
import { privateJson } from '../../../../lib/server/backend';
import { isSameOrigin, SESSION_COOKIE_NAME, sessionCookie } from '../../../../lib/server/session';

export async function POST(request: Request) {
  if (!isSameOrigin(request)) return privateJson({ detail: 'Not allowed.' }, 403);
  (await cookies()).set(SESSION_COOKIE_NAME, '', { ...sessionCookie, maxAge: 0 });
  return privateJson({ data: { authenticated: false } });
}
