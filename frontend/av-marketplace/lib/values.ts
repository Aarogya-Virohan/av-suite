export type Json = Record<string, unknown>;

export function isRecord(value: unknown): value is Json {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

/** A non-empty string, or null. */
export function text(value: unknown): string | null {
  return typeof value === 'string' && value.trim() ? value : null;
}

export const isUuid = (value: unknown): value is string => typeof value === 'string' && /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(value);

/** Only complete http:// and https:// addresses may become a link. */
export function safeUrl(value: unknown): string | null {
  if (typeof value !== 'string' || !/^https?:\/\//i.test(value)) return null;
  try {
    const url = new URL(value);
    return url.protocol === 'http:' || url.protocol === 'https:' ? value : null;
  } catch {
    return null;
  }
}

/** The error code of an API answer: {detail: {code}} or {meta: {error: {code}}}. */
export function errorCode(payload: unknown): string | null {
  if (!isRecord(payload)) return null;
  if (isRecord(payload.detail)) return text(payload.detail.code);
  if (isRecord(payload.meta) && isRecord(payload.meta.error)) return text(payload.meta.error.code);
  return null;
}
