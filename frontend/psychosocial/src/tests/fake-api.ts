/**
 * Test double for @/lib/api. A test registers the routes it expects; anything
 * else fails loudly, so a role that must NOT reach an endpoint is caught.
 */
export type Ctx = { query: URLSearchParams; body: unknown };
type Handler = unknown | ((ctx: Ctx) => unknown);

export const calls: { method: string; path: string; body?: unknown; routed: boolean }[] = [];
let routes: Record<string, Handler> = {};

export function setRoutes(next: Record<string, Handler>) {
  routes = next;
  calls.length = 0;
}
export function called(method: string, pathStart: string): boolean {
  return calls.some((c) => c.method === method && c.path.startsWith(pathStart));
}

export class ApiError extends Error {
  status: number;
  code: string | null;
  details?: Record<string, unknown>;
  constructor(status: number, message: string, code: string | null, details?: Record<string, unknown>) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

async function run(method: string, full: string, body?: unknown): Promise<{ data: unknown; meta?: unknown }> {
  const [path, qs = ''] = full.split('?');
  const handler = routes[`${method} ${path}`];
  const routed = `${method} ${path}` in routes;
  calls.push({ method, path: full, body, routed });
  if (!routed) throw new Error(`unrouted ${method} ${full}`);
  const out = typeof handler === 'function' ? (handler as (c: Ctx) => unknown)({ query: new URLSearchParams(qs), body }) : handler;
  if (out instanceof Error) throw out;
  if (out && typeof out === 'object' && !Array.isArray(out) && 'data' in (out as object) && 'meta' in (out as object)) {
    return out as { data: unknown; meta?: unknown };
  }
  const n = Array.isArray(out) ? out.length : 1;
  return { data: out, meta: { total: n, page: 1, page_size: Math.max(n, 1) } };
}

export const api = {
  get: <T,>(p: string) => run('GET', p).then((r) => r.data as T),
  getPage: <T,>(p: string) => run('GET', p) as Promise<{ data: T; meta: { total: number; page: number; page_size: number } }>,
  post: <T,>(p: string, b?: unknown) => run('POST', p, b ?? {}).then((r) => r.data as T),
  put: <T,>(p: string, b: unknown) => run('PUT', p, b).then((r) => r.data as T),
};
export const publicApi = api;
export const API_URL = 'http://localhost:8000';
export const downloadFile = async (path: string) => {
  calls.push({ method: 'DOWNLOAD', path, routed: true });
};
