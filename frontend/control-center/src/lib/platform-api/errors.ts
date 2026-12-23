import type { MetaErrorDetails } from './types';

/**
 * Error codes the console reacts to. The backend sends them in
 * {data: null, meta: {error: {code, message, field}}}.
 * confirm in S2/S3: final code names of the platform routes.
 */
export const PLATFORM_ERROR_CODES = {
  UNAUTHORIZED: 'UNAUTHORIZED',
  FORBIDDEN: 'FORBIDDEN',
  NOT_FOUND: 'NOT_FOUND',
  VALIDATION_ERROR: 'VALIDATION_ERROR',
  CONFLICT: 'CONFLICT',
  MFA_INVALID: 'MFA_INVALID',
  MFA_REQUIRED: 'MFA_REQUIRED',
  PASSWORD_POLICY: 'PASSWORD_POLICY',
  CURRENT_PASSWORD_INCORRECT: 'CURRENT_PASSWORD_INCORRECT',
  PASSWORD_CHANGE_REQUIRED: 'PASSWORD_CHANGE_REQUIRED',
  NETWORK_ERROR: 'NETWORK_ERROR',
} as const;

export class PlatformApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly field: string | null;
  /** Full place of a validation error, e.g. ['blocks', 2, 'heading', 'text']. Null when the server gives none. */
  readonly path: readonly (string | number)[] | null;

  constructor(status: number, details: MetaErrorDetails, path: readonly (string | number)[] | null = null) {
    super(details.message);
    this.name = 'PlatformApiError';
    this.status = status;
    this.code = details.code;
    this.field = details.field ?? null;
    this.path = path;
  }
}

export function isPlatformApiError(error: unknown): error is PlatformApiError {
  return error instanceof PlatformApiError;
}

/** Human message for a failed call, safe to show in a toast. */
export function errorMessage(error: unknown, fallback = 'Something went wrong. Please try again.'): string {
  if (isPlatformApiError(error)) return error.message || fallback;
  return fallback;
}
