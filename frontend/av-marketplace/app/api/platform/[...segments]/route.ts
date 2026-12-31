import { cookies } from 'next/headers';
import { getBackendApiUrl, privateJson, readJson } from '../../../../lib/server/backend';
import { platformRoute } from '../../../../lib/server/platform';
import { isSameOrigin, SESSION_COOKIE_NAME, sessionCookie } from '../../../../lib/server/session';
import { errorCode, type Json } from '../../../../lib/values';

// Checkout, confirm and cancel wait for Razorpay.
export const maxDuration = 60;

type Context = { params: Promise<{ segments: string[] }> };

const MAX_BODY = 4000;
const unavailable = () => privateJson({ detail: 'Not available right now.' }, 503);

async function readBody(request: Request): Promise<unknown> {
  const words = await request.text();
  if (words.length > MAX_BODY) return null;
  try { return JSON.parse(words); } catch { return null; }
}

function pdf(response: Response): Response {
  const name = /filename="?([\w.-]{1,80}\.pdf)"?/i.exec(response.headers.get('content-disposition') ?? '')?.[1] ?? 'invoice.pdf';
  return new Response(response.body, {
    headers: {
      'Content-Type': 'application/pdf',
      'Content-Disposition': `attachment; filename="${name}"`,
      'Cache-Control': 'no-store',
      'X-Content-Type-Options': 'nosniff',
    },
  });
}

async function pass(method: 'GET' | 'POST', request: Request, { params }: Context): Promise<Response> {
  const route = platformRoute(method, (await params).segments);
  if (!route) return privateJson({ detail: 'Not found.' }, 404);
  if (method === 'POST' && !isSameOrigin(request)) return privateJson({ detail: 'Not allowed.' }, 403);

  const jar = await cookies();
  const session = jar.get(SESSION_COOKIE_NAME)?.value;
  if (!session) return privateJson({ detail: 'Please sign in.' }, 401);

  let body: Json | null = null;
  if (route.body) {
    body = route.body(await readBody(request));
    if (!body) return privateJson({ detail: 'Please check your details and try again.' }, 422);
  }

  try {
    const response = await fetch(getBackendApiUrl(route.path), {
      method,
      headers: { Authorization: `Bearer ${session}`, Accept: route.file ? 'application/pdf' : 'application/json', ...(body ? { 'Content-Type': 'application/json' } : {}) },
      ...(body ? { body: JSON.stringify(body) } : {}),
      cache: 'no-store',
      signal: AbortSignal.timeout(route.timeoutMs),
    });
    if (route.file && response.ok) return response.headers.get('content-type')?.startsWith('application/pdf') ? pdf(response) : unavailable();
    const payload = await readJson(response);
    // Only an answer that says what is wrong is passed on, for example "payments are off".
    if (response.status >= 500 && !errorCode(payload)) return unavailable();
    if (response.status === 401 && route.endsSession) jar.set(SESSION_COOKIE_NAME, '', { ...sessionCookie, maxAge: 0 });
    return privateJson(payload, response.status);
  } catch {
    return unavailable();
  }
}

export const GET = (request: Request, context: Context) => pass('GET', request, context);
export const POST = (request: Request, context: Context) => pass('POST', request, context);
