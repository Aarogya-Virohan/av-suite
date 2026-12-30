import { clearStoredToken, getStoredToken } from './auth';
import { BASE_PATH, redirectToHubLogin, rememberPageOwner } from './hub';
import { IDEMPOTENCY_HEADER, answerLeavesOpen, joinSame, startSave } from './api-errors-once';
import { handlePasswordChangeRequired, permissionSafeMessage } from './api-errors';
import { SUSPENDED_CODE, reportSuspended } from './suspended';
import { filenameFromDisposition } from './download-name';

export const API_URL = (process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000').replace(/\/$/, '');

export class ApiError extends Error {
  status: number;
  code: string | null;
  // Extra fields of a {detail: {code, message, ...}} error, e.g. attempts_left.
  details?: Record<string, unknown>;

  constructor(status: number, message: string, code: string | null, details?: Record<string, unknown>) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

interface Envelope<T> {
  data: T;
  meta?: { total?: number; page?: number; page_size?: number } | null;
}

/** Plain words when the server sent none. Same sentences as the other tools. */
function friendlyStatus(status: number): string {
  if (status === 401) return 'Your session has ended. Please sign in again.';
  if (status === 403) return 'You do not have access to this.';
  if (status === 404) return 'Not found.';
  if (status >= 500) return 'The server ran into a problem. Please try again.';
  return 'Something went wrong. Please try again.';
}

/**
 * The backend answers errors in three shapes: {detail: string},
 * {detail: {code, message}} and {meta: {error: {code, message}}}.
 * Validation errors come as {detail: [{msg}]}.
 */
function readError(status: number, body: unknown): ApiError {
  const b = (body ?? {}) as {
    detail?: unknown;
    meta?: { error?: { code?: string; message?: string; details?: Record<string, unknown> } } | null;
  };
  if (typeof b.detail === 'string') return new ApiError(status, b.detail, null);
  if (Array.isArray(b.detail)) {
    const msg = b.detail.map((d: { msg?: string }) => d?.msg).filter(Boolean).join('; ');
    return new ApiError(status, msg || 'Please check the form and try again.', 'VALIDATION');
  }
  if (b.detail && typeof b.detail === 'object') {
    const d = b.detail as { code?: string; message?: string } & Record<string, unknown>;
    return new ApiError(status, d.message || 'Something went wrong.', d.code ?? null, d);
  }
  if (b.meta?.error) {
    return new ApiError(status, b.meta.error.message || 'Something went wrong.', b.meta.error.code ?? null, b.meta.error.details);
  }
  return new ApiError(status, friendlyStatus(status), null);
}

type RequestInitOptions = { method?: string; body?: unknown; auth?: boolean };

/** A double click on the same button is one request (BT-B6). */
function request<T>(path: string, init: RequestInitOptions = {}): Promise<Envelope<T>> {
  const text = init.body === undefined ? '' : JSON.stringify(init.body);
  const token = init.auth === false ? null : getStoredToken();
  return joinSame(init.method ?? 'GET', path, text, token, () => send<T>(path, init, text));
}

async function send<T>(path: string, init: RequestInitOptions, text: string): Promise<Envelope<T>> {
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (init.body !== undefined) headers['Content-Type'] = 'application/json';
  if (init.auth !== false) {
    const token = getStoredToken();
    if (token) {
      headers.Authorization = `Bearer ${token}`;
      rememberPageOwner(token);
    }
  }
  // BT-B5: a repeated save carries the key of the first one.
  const save = startSave(init.method ?? 'GET', path, text, headers.Authorization);
  if (save) headers[IDEMPOTENCY_HEADER] = save.key;

  let res: Response;
  try {
    res = await fetch(`${API_URL}/api/v1${path}`, {
      method: init.method ?? 'GET',
      headers,
      body: init.body === undefined ? undefined : text,
      cache: 'no-store',
    });
    if (save && (await answerLeavesOpen(res))) save.lost();
  } catch {
    save?.lost();
    throw new ApiError(0, 'Could not reach the server. Check your connection and try again.', 'NETWORK');
  }

  let body: unknown = null;
  try {
    body = await res.json();
  } catch {
    /* empty or non-JSON body */
  }

  if (!res.ok) {
    const err = readError(res.status, body);
    // A raw capability key never reaches the screen.
    err.message = permissionSafeMessage(res.status, err.message, err.code) ?? err.message;
    // Temporary password: the CRM holds the change-password screen.
    if (init.auth !== false) handlePasswordChangeRequired(res.status, err.code);
    // U4: clinic or organization paused (staff calls only; the patient
    // screener is public): clear the session, full-page screen.
    if (res.status === 403 && err.code === SUSPENDED_CODE && init.auth !== false) {
      reportSuspended(err.details);
      throw err;
    }
    if (res.status === 401 && init.auth !== false) {
      clearStoredToken();
      if (typeof window !== 'undefined' && !window.location.pathname.startsWith(`${BASE_PATH}/login`)) {
        // A full page load on purpose: it also drops the React Query cache that holds the
        // previous session's patient data. This helper runs outside React, so useRouter is not available.
        // Hub mode: the common AV Suite login in the CRM (HUB-4).
        if (!redirectToHubLogin({ expired: true })) {
          // eslint-disable-next-line @next/next/no-location-assign-relative-destination
          window.location.assign(`${BASE_PATH}/login`);
        }
      }
    }
    throw err;
  }
  return body as Envelope<T>;
}

export const api = {
  get: <T,>(path: string) => request<T>(path).then((r) => r.data),
  getPage: <T,>(path: string) => request<T>(path),
  post: <T,>(path: string, body?: unknown) => request<T>(path, { method: 'POST', body: body ?? {} }).then((r) => r.data),
  put: <T,>(path: string, body: unknown) => request<T>(path, { method: 'PUT', body }).then((r) => r.data),
};

export const publicApi = {
  get: <T,>(path: string) => request<T>(path, { auth: false }).then((r) => r.data),
  post: <T,>(path: string, body?: unknown) =>
    request<T>(path, { method: 'POST', body: body ?? {}, auth: false }).then((r) => r.data),
};

/**
 * Download a file from an authenticated endpoint (the PDF summary). The token
 * goes in the Authorization header, so the file never needs a public URL.
 */
export async function downloadFile(path: string, fallbackName: string): Promise<void> {
  const token = getStoredToken();
  let res: Response;
  try {
    res = await fetch(`${API_URL}/api/v1${path}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      cache: 'no-store',
    });
  } catch {
    throw new ApiError(0, 'Could not reach the server. Check your connection and try again.', 'NETWORK');
  }
  if (!res.ok) {
    let body: unknown = null;
    try {
      body = await res.json();
    } catch {
      /* not JSON */
    }
    const err = readError(res.status, body);
    if (res.status === 403 && err.code === SUSPENDED_CODE) reportSuspended(err.details);
    throw err;
  }
  // N2: the server names the file "<Patient Name> (<CODE>-PSY-000002).pdf".
  const savedName = filenameFromDisposition(res.headers.get('Content-Disposition'));
  const url = URL.createObjectURL(await res.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = savedName ?? fallbackName;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
