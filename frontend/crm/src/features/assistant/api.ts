import { apiClient } from '../../lib/api-client';

export type AssistantIntent = 'help' | 'pubmed' | 'appointments';
export type AssistantHelpSection = 'appointments' | 'patients' | 'exercises' | 'billing';
export type AssistantPubMedTopic =
  | 'low_back_pain'
  | 'knee_osteoarthritis'
  | 'shoulder_pain'
  | 'stroke_rehabilitation';

export interface AssistantRequestPayload {
  conversation_id: string;
  idempotency_key: string;
  intent: AssistantIntent;
  message?: string | null;
  history_token?: string | null;
  section?: AssistantHelpSection | null;
  topic?: AssistantPubMedTopic | null;
  date_from?: string | null;
  date_to?: string | null;
}

export interface AssistantResponsePayload {
  answer: string;
  disclaimer: string;
  history_token?: string | null;
}

export interface AssistantSource {
  title: string;
  url: string | null;
  note?: string;
}

export type AssistantErrorKind =
  | 'disabled'
  | 'busy'
  | 'too_long'
  | 'usage_limit'
  | 'rate_limit'
  | 'no_access'
  | 'session_expired'
  | 'daily_limit'
  | 'network';

export interface AssistantErrorInfo {
  kind: AssistantErrorKind;
  message: string;
  resetConversationRequired?: boolean;
}

export type AssistantAccessState = 'available' | 'no_access' | 'unavailable';

export function assistantAccessState(
  capabilities: Record<string, string> | null | undefined,
  available?: boolean | null,
): AssistantAccessState {
  const permission = capabilities?.['assistant.use'];
  if (permission !== 'all' && permission !== 'own') return 'no_access';
  return available === true ? 'available' : 'unavailable';
}

/** Counts Unicode code points, matching Python's string length validation. */
export function assistantMessageLength(message: string): number {
  return Array.from(message).length;
}

export interface AetherStatusResponse {
  available: boolean;
  max_question_characters: number;
}

export async function fetchAetherStatus(): Promise<AetherStatusResponse> {
  const response = await apiClient.get<AetherStatusResponse>('/aether/status');
  return response.data;
}

export const ASSISTANT_DISCLAIMER =
  'This information is general and is not a substitute for professional clinical judgment.';

export const ASSISTANT_MESSAGES = {
  disabled: 'The assistant is currently unavailable. Please try again later.',
  busy: 'The assistant is temporarily unavailable. Please try again shortly.',
  tooLong: 'Your question exceeds the supported length. Please shorten it and try again.',
  usageLimit: 'Your clinic has reached its assistant usage limit. Please contact your clinic administrator.',
  rateLimit: 'Please wait a moment before sending another request.',
  dailyLimit: 'Your clinic has reached its daily assistant limit. Please try again tomorrow.',
  noAccess: "You don't have access to the assistant. Please ask your clinic administrator.",
  sessionExpired: 'Your conversation session has expired. Please start a new conversation.',
  failure: "We couldn't complete that request. Please try again.",
} as const;

export const MAX_ASSISTANT_DATE_RANGE_DAYS = 31;
const ISO_DATE_PATTERN = /^\d{4}-\d{2}-\d{2}$/;
const MS_PER_DAY = 24 * 60 * 60 * 1000;

function parseStrictUtcDate(value: string): Date | null {
  if (!ISO_DATE_PATTERN.test(value)) return null;
  const parsed = new Date(`${value}T00:00:00Z`);
  if (Number.isNaN(parsed.getTime())) return null;
  return parsed.toISOString().slice(0, 10) === value ? parsed : null;
}

/**
 * Validates an inclusive calendar date range (up to 31 calendar days total,
 * e.g. Dec 1 to Dec 31 = 31 days). Always a safe subset of PR-B's backend
 * `(end - start).days > 31` check.
 */
export function validateAssistantDateRange(dateFrom: string, dateTo: string): string | null {
  if (!dateFrom || !dateTo) {
    return 'Please choose both a start date and an end date.';
  }
  const start = parseStrictUtcDate(dateFrom);
  const end = parseStrictUtcDate(dateTo);
  if (!start || !end) {
    return 'Please choose valid dates.';
  }
  if (end < start) {
    return 'The end date must be on or after the start date.';
  }
  const inclusiveDays = Math.round((end.getTime() - start.getTime()) / MS_PER_DAY) + 1;
  if (inclusiveDays > MAX_ASSISTANT_DATE_RANGE_DAYS) {
    return 'Please choose a date range of 31 days or fewer.';
  }
  return null;
}

export const HELP_SECTION_OPTIONS: { value: AssistantHelpSection; label: string }[] = [
  { value: 'appointments', label: 'Appointments' },
  { value: 'patients', label: 'Patients' },
  { value: 'exercises', label: 'Exercise Library' },
  { value: 'billing', label: 'Billing' },
];

export const PUBMED_TOPIC_OPTIONS: { value: AssistantPubMedTopic; label: string }[] = [
  { value: 'low_back_pain', label: 'Low back pain' },
  { value: 'knee_osteoarthritis', label: 'Knee osteoarthritis' },
  { value: 'shoulder_pain', label: 'Shoulder pain' },
  { value: 'stroke_rehabilitation', label: 'Stroke rehabilitation' },
];

export const ASSISTANT_INTENT_OPTIONS: {
  value: AssistantIntent;
  label: string;
  description: string;
}[] = [
  {
    value: 'help',
    label: 'Clinic help',
    description: 'Guidance on using Appointments, Patients, Exercise Library, or Billing',
  },
  {
    value: 'pubmed',
    label: 'Research summary',
    description: 'Look up published rehabilitation research with source links',
  },
  {
    value: 'appointments',
    label: 'Schedule overview',
    description: 'Review upcoming appointment times for a date range',
  },
];

const CITATION_SECTION_HEADER = 'PubMed research results:';
const CITATION_WITH_LINK = /^-\s+(.+?)\s+\(PMID:\s*([1-9][0-9]{0,11})\)\s+—\s+(https:\/\/[^\s]+)$/;
const CITATION_WITHOUT_LINK = /^-\s+(.+?)\s+\((PMID unavailable; PubMed link omitted\.)\)$/;

function isSafeHttpsUrl(raw: string): boolean {
  try {
    const parsed = new URL(raw);
    return parsed.protocol === 'https:' && parsed.username === '' && parsed.password === '';
  } catch {
    return false;
  }
}

/**
 * Splits a reviewed PR-B assistant answer into clean body text and verified
 * source links, removing the trailing duplicate disclaimer so the UI shows it
 * once in a dedicated place.
 */
export function parseAssistantAnswer(
  rawAnswer: string,
  disclaimer: string = ASSISTANT_DISCLAIMER,
): { text: string; sources: AssistantSource[] } {
  let body = (rawAnswer ?? '').replace(/\r\n?/g, '\n').trim();
  const candidates = [disclaimer, ASSISTANT_DISCLAIMER]
    .map((value) => (value ?? '').trim())
    .filter(Boolean);

  for (const candidate of candidates) {
    if (body.endsWith(candidate)) {
      body = body.slice(0, body.length - candidate.length).trim();
      break;
    }
  }

  const sources: AssistantSource[] = [];
  const headerIndex = body.indexOf(CITATION_SECTION_HEADER);

  if (headerIndex !== -1) {
    const before = body.slice(0, headerIndex).trim();
    const afterSection = body.slice(headerIndex + CITATION_SECTION_HEADER.length).trim();
    const lines = afterSection.split('\n');
    const leftover: string[] = [];

    for (const rawLine of lines) {
      const line = rawLine.trim();
      if (!line) continue;

      const withLink = CITATION_WITH_LINK.exec(line);
      if (withLink) {
        const [, title, , url] = withLink;
        sources.push({
          title: title.trim(),
          url: isSafeHttpsUrl(url) ? url : null,
        });
        continue;
      }

      const withoutLink = CITATION_WITHOUT_LINK.exec(line);
      if (withoutLink) {
        const [, title, note] = withoutLink;
        sources.push({ title: title.trim(), url: null, note });
        continue;
      }

      leftover.push(line);
    }

    body = [before, leftover.join('\n')].filter(Boolean).join('\n\n');
  }

  return { text: normalizeAssistantMarkdown(body), sources };
}

function normalizeAssistantMarkdown(text: string): string {
  return text
    .replace(/```[^\n]*\n?/g, '')
    .replace(/```/g, '')
    .replace(/<[^>]*>/g, '')
    .replace(/!\[([^\]]*)\]\([^)]+\)/g, '$1')
    .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '$1 ($2)')
    .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
    .replace(/\*\*([\s\S]*?)\*\*/g, '$1')
    .replace(/__([\s\S]*?)__/g, '$1')
    .replace(/~~([\s\S]*?)~~/g, '$1')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/(?<!\*)\*([^*\n]+)\*(?!\*)/g, '$1')
    .replace(/(?<!_)_([^_\n]+)_(?!_)/g, '$1')
    .replace(/^\s{0,3}#{1,6}\s+/gm, '')
    .replace(/^\s{0,3}>\s?/gm, '')
    .replace(/^\s*[-+*]\s+/gm, '• ')
    .replace(/^\s*\|(?:\s*:?-+:?\s*\|)+\s*$/gm, '')
    .replace(/^\s*\|(.+)\|\s*$/gm, (_, row: string) =>
      row
        .split('|')
        .map((cell) => cell.trim())
        .join(' · '),
    )
    .replace(/\*{1,3}|~{2,}|`{1,3}/g, '')
    .replace(/[ \t]+\n/g, '\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

/**
 * Maps any failed assistant API request to calm, clinic-safe copy.
 * Raw backend error strings, error codes, stack traces, and internal names are
 * never returned to the screen.
 */
export function mapAssistantError(error: unknown): AssistantErrorInfo {
  const err = error as {
    response?: { status?: number; data?: { detail?: unknown; message?: unknown } };
    message?: string;
    apiErrorCode?: string;
  } | null;

  const status = err?.response?.status;
  const code = err?.apiErrorCode;

  // Structured backend error codes (PR #140 contract) take precedence over
  // English-text matching so failure copy never leaks raw backend strings.
  if (code === 'CONVERSATION_EXPIRED') {
    return {
      kind: 'session_expired',
      message: ASSISTANT_MESSAGES.sessionExpired,
      resetConversationRequired: true,
    };
  }

  if (code === 'ASSISTANT_DAILY_LIMIT') {
    return {
      kind: 'daily_limit',
      message: ASSISTANT_MESSAGES.dailyLimit,
    };
  }

  if (code === 'ASSISTANT_BUSY') {
    return { kind: 'busy', message: ASSISTANT_MESSAGES.busy };
  }

  if (code === 'ASSISTANT_UNAVAILABLE') {
    return { kind: 'disabled', message: ASSISTANT_MESSAGES.disabled };
  }

  if (code === 'RATE_LIMITED') {
    return { kind: 'rate_limit', message: ASSISTANT_MESSAGES.rateLimit };
  }

  const rawDetail =
    typeof err?.response?.data?.detail === 'string'
      ? err.response.data.detail
      : typeof err?.message === 'string'
        ? err.message
        : '';
  const lower = rawDetail.toLowerCase();

  if (status === 413) {
    return { kind: 'too_long', message: ASSISTANT_MESSAGES.tooLong };
  }

  if (lower.includes('busy') || lower.includes('temporarily unavailable')) {
    return { kind: 'busy', message: ASSISTANT_MESSAGES.busy };
  }

  if (status === 429) {
    if (lower.includes('usage limit') || lower.includes('question limit') || lower.includes('budget')) {
      return { kind: 'usage_limit', message: ASSISTANT_MESSAGES.usageLimit };
    }
    return { kind: 'rate_limit', message: ASSISTANT_MESSAGES.rateLimit };
  }

  if (status === 503) {
    return { kind: 'disabled', message: ASSISTANT_MESSAGES.disabled };
  }

  if (status === 403) {
    return { kind: 'no_access', message: ASSISTANT_MESSAGES.noAccess };
  }

  if (status === 400 && lower.includes('history token')) {
    return {
      kind: 'session_expired',
      message: ASSISTANT_MESSAGES.sessionExpired,
      resetConversationRequired: true,
    };
  }

  return { kind: 'network', message: ASSISTANT_MESSAGES.failure };
}

export function createAssistantId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  // Fallback RFC 4122 v4 UUID for environments without crypto.randomUUID.
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (char) => {
    const rand = Math.floor(Math.random() * 16);
    const value = char === 'x' ? rand : (rand & 0x3) | 0x8;
    return value.toString(16);
  });
}

export function defaultDateRange(today: Date = new Date()): { dateFrom: string; dateTo: string } {
  const toIsoDate = (date: Date) => {
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, '0');
    const day = String(date.getDate()).padStart(2, '0');
    return `${year}-${month}-${day}`;
  };
  const end = new Date(today);
  end.setDate(end.getDate() + 6);
  return { dateFrom: toIsoDate(today), dateTo: toIsoDate(end) };
}

export function isRequestAborted(error: unknown): boolean {
  if (!error || typeof error !== 'object') return false;
  const err = error as { name?: string; code?: string };
  return err.name === 'CanceledError' || err.name === 'AbortError' || err.code === 'ERR_CANCELED';
}

export async function sendAssistantMessage(
  payload: AssistantRequestPayload,
  signal?: AbortSignal,
): Promise<AssistantResponsePayload> {
  const response = await apiClient.post<AssistantResponsePayload>('/aether/assistant', payload, {
    signal,
  });
  return response.data;
}
