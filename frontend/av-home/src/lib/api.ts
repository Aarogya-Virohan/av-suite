/**
 * Calls to the AV Suite API. Same contract as the CRM client
 * (frontend/crm/src/lib/api-client.ts): bearer token, {data, meta} envelope,
 * errors as FastAPI {detail} or {meta: {error: {code, message}}}.
 */
import { clearSession, getToken } from './session';

const rawBase = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
export const API_BASE_URL = `${rawBase.replace(/\/+$/, '')}/api/v1`;

export const SUSPENDED_CODE = 'WORKSPACE_SUSPENDED';
export const WORKSPACE_CHOICE_CODE = 'WORKSPACE_SELECTION_REQUIRED';
export const PASSWORD_CHANGE_CODE = 'PASSWORD_CHANGE_REQUIRED';

export interface WorkspaceOption {
  clinic_id: string;
  name: string;
  role: string;
}

export class ApiError extends Error {
  status: number;
  code?: string;
  workspaces?: WorkspaceOption[];

  constructor(status: number, message: string, code?: string, workspaces?: WorkspaceOption[]) {
    super(message);
    this.status = status;
    this.code = code;
    this.workspaces = workspaces;
  }
}

const GENERIC = 'Something did not work. Please try again.';

/** Turns an error body into ApiError with a message a clinic user can read. */
export function toApiError(status: number, body: unknown): ApiError {
  const b = (body ?? {}) as {
    detail?: unknown;
    message?: unknown;
    meta?: { error?: { code?: unknown; message?: unknown } } | null;
  };
  let message: string | undefined;
  let code: string | undefined;
  let workspaces: WorkspaceOption[] | undefined;
  const env = b.meta?.error;
  if (typeof b.detail === 'string') {
    message = b.detail;
  } else if (b.detail && typeof b.detail === 'object' && !Array.isArray(b.detail)) {
    const d = b.detail as { code?: unknown; message?: unknown; workspaces?: unknown };
    if (typeof d.message === 'string') message = d.message;
    if (typeof d.code === 'string') code = d.code;
    if (Array.isArray(d.workspaces)) {
      workspaces = d.workspaces.filter(
        (w): w is WorkspaceOption =>
          !!w && typeof w === 'object' && typeof (w as WorkspaceOption).clinic_id === 'string' && typeof (w as WorkspaceOption).name === 'string',
      );
    }
  } else if (env && typeof env.message === 'string') {
    message = env.message;
  } else if (typeof b.message === 'string') {
    message = b.message;
  }
  if (env && typeof env.code === 'string') code = env.code;
  if (status === 401 && !message) message = 'Please sign in again.';
  // Never show raw capability keys from a plain 403 (same rule as the CRM).
  if (status === 403 && !code) message = "You don't have access to this. Ask your admin.";
  if (status >= 500 || !message) message = GENERIC;
  return new ApiError(status, message, code, workspaces);
}

/** Unwraps the {data} envelope; plain bodies pass through. */
export function unwrap<T>(body: unknown): T {
  if (body && typeof body === 'object' && 'data' in (body as Record<string, unknown>)) {
    return (body as { data: T }).data;
  }
  return body as T;
}

export async function apiFetch<T>(path: string, init: { method?: string; body?: unknown; auth?: boolean } = {}): Promise<T> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  if (init.auth !== false) {
    const token = getToken();
    if (token) headers.Authorization = `Bearer ${token}`;
  }
  let res: Response;
  try {
    res = await fetch(`${API_BASE_URL}${path}`, {
      method: init.method ?? 'GET',
      headers,
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
    });
  } catch {
    throw new ApiError(0, 'Could not reach AV Suite. Please check your internet connection.');
  }
  let body: unknown = null;
  try {
    body = await res.json();
  } catch {
    body = null;
  }
  if (!res.ok) {
    const err = toApiError(res.status, body);
    if (res.status === 401 && init.auth !== false) clearSession();
    if (err.code === SUSPENDED_CODE) clearSession();
    throw err;
  }
  return unwrap<T>(body);
}
