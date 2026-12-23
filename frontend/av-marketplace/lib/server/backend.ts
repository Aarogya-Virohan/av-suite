export function getBackendApiUrl(path: string): string {
  const configuredUrl = process.env.BACKEND_API_URL?.trim();
  if (!configuredUrl) {
    throw new Error('BACKEND_API_URL is not configured.');
  }

  const baseUrl = new URL(configuredUrl);
  if (!['http:', 'https:'].includes(baseUrl.protocol) || baseUrl.pathname !== '/') {
    throw new Error('BACKEND_API_URL must be an HTTP(S) origin without a path.');
  }

  return new URL(`/api/v1/${path}`, baseUrl).toString();
}

export async function readJson(response: Response): Promise<unknown> {
  return response.json().catch(() => null);
}

/** Answers of our own routes are about one person and are never cached. */
export function privateJson(body: unknown, status = 200): Response {
  return Response.json(body, { status, headers: { 'Cache-Control': 'no-store' } });
}
