import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../../lib/api-client';
import { setStoredToken } from '../../lib/auth';
import { useAuthStore } from '../../store';
import { tokenFromAnswer } from './api';

/**
 * AUTH-b: two-step sign-in (an authenticator app code after the password).
 * Words on screen: "two-step sign-in", "code", "recovery code". Never the
 * technical names.
 */

export interface TwoStepStatus {
  on: boolean;
  on_since: string | null;
  /** Only a yes / no: 2 or fewer recovery codes left. The number is never sent. */
  recovery_codes_low: boolean;
  available: boolean;
  setup_required: boolean;
  /** Reminder mode: offer setup after sign-in, never block. */
  reminder: boolean;
}

const STATUS_KEY = ['two-step-status'];

function unwrap<T>(body: unknown): T {
  const b = body as { data?: T } | T;
  return ((b as { data?: T })?.data ?? b) as T;
}

/** Sign-in challenge from a 400 login answer, or null. */
export function loginStepFromError(err: unknown): { code: string; challenge: string } | null {
  const detail = (err as { response?: { data?: { detail?: unknown } } } | null)?.response?.data?.detail as
    | { code?: unknown; challenge_token?: unknown }
    | undefined;
  if (!detail || typeof detail !== 'object') return null;
  if (typeof detail.code !== 'string' || typeof detail.challenge_token !== 'string') return null;
  return { code: detail.code, challenge: detail.challenge_token };
}

/** Keep only digits, at most 6: people paste "123 456". */
export function cleanCode(value: string): string {
  return value.replace(/\D/g, '').slice(0, 6);
}

/** The key in groups of four, easier to type by hand. */
export function groupKey(key: string): string {
  return key.replace(/(.{4})/g, '$1 ').trim();
}

export function recoveryCodesText(codes: string[], email: string | null): string {
  return [
    'AV Suite recovery codes',
    email ? `Account: ${email}` : '',
    'Each code works once. Keep them somewhere safe, away from your phone.',
    '',
    ...codes,
    '',
  ]
    .filter((line, i) => line !== '' || i > 2)
    .join('\n');
}

function useNewToken() {
  return (body: unknown) => {
    const token = tokenFromAnswer(body);
    if (!token) return;
    setStoredToken(token);
    useAuthStore.getState().setToken(token);
  };
}

export function useTwoStepStatus(enabled = true) {
  return useQuery({
    queryKey: STATUS_KEY,
    enabled,
    queryFn: async () => unwrap<TwoStepStatus>((await apiClient.get('/two-step')).data),
  });
}

export function useStartSetup() {
  return useMutation({
    gcTime: 0,
    mutationFn: async (password: string) =>
      unwrap<{ key: string; qr_text: string; account: string }>((await apiClient.post('/two-step/setup', { password })).data),
  });
}

export function useEnableTwoStep() {
  const qc = useQueryClient();
  const applyToken = useNewToken();
  return useMutation({
    gcTime: 0,
    mutationFn: async (code: string) => (await apiClient.post('/two-step/enable', { code })).data,
    onSuccess: (body) => {
      applyToken(body);
      void qc.invalidateQueries({ queryKey: STATUS_KEY });
    },
  });
}

export interface ConfirmInput {
  password: string;
  code?: string;
  recovery_code?: string;
}

export function useNewRecoveryCodes() {
  const qc = useQueryClient();
  return useMutation({
    gcTime: 0,
    mutationFn: async (input: ConfirmInput) =>
      unwrap<{ recovery_codes: string[] }>((await apiClient.post('/two-step/recovery-codes', input)).data).recovery_codes,
    onSuccess: () => void qc.invalidateQueries({ queryKey: STATUS_KEY }),
  });
}

export function useNewPhoneStart() {
  return useMutation({
    gcTime: 0,
    mutationFn: async (input: ConfirmInput) =>
      unwrap<{ key: string; qr_text: string; setup_token: string }>((await apiClient.post('/two-step/new-phone/start', input)).data),
  });
}

export function useNewPhoneFinish() {
  const qc = useQueryClient();
  const applyToken = useNewToken();
  return useMutation({
    gcTime: 0,
    mutationFn: async (input: { setup_token: string; code: string }) =>
      (await apiClient.post('/two-step/new-phone/finish', input)).data,
    onSuccess: (body) => {
      applyToken(body);
      void qc.invalidateQueries({ queryKey: STATUS_KEY });
    },
  });
}

export function useResetColleagueTwoStep() {
  return useMutation({
    mutationFn: async (userId: string) =>
      unwrap<{ was_on: boolean }>((await apiClient.post(`/two-step/users/${encodeURIComponent(userId)}/reset`)).data),
  });
}

export function recoveryCodesFrom(body: unknown): string[] {
  const codes = unwrap<{ recovery_codes?: unknown }>(body)?.recovery_codes;
  return Array.isArray(codes) ? codes.filter((c): c is string => typeof c === 'string') : [];
}

// ------------------------------------------------------------------ remember this computer
// Kept per person (by email) in this browser, so two people on one computer
// each have their own. Signing out keeps it. Old or refused ones are removed.

const REMEMBER_PREFIX = 'av_remember_computer:';

function rememberKey(email: string): string {
  return REMEMBER_PREFIX + email.trim().toLowerCase();
}

export function saveRememberToken(email: string, token: string, until: string | null | undefined): void {
  try {
    window.localStorage.setItem(rememberKey(email), JSON.stringify({ token, until: until ?? null }));
  } catch {
    // storage blocked: the code is simply asked next time
  }
}

export function readRememberToken(email: string): string | null {
  try {
    const raw = window.localStorage.getItem(rememberKey(email));
    if (!raw) return null;
    const value = JSON.parse(raw) as { token?: unknown; until?: unknown };
    const until = typeof value.until === 'string' ? Date.parse(value.until) : NaN;
    if (typeof value.token !== 'string' || (!Number.isNaN(until) && until <= Date.now())) {
      window.localStorage.removeItem(rememberKey(email));
      return null;
    }
    return value.token;
  } catch {
    return null;
  }
}

export function forgetRememberToken(email: string): void {
  try {
    window.localStorage.removeItem(rememberKey(email));
  } catch {
    // nothing to do
  }
}

/** remember_token / remember_until from a code answer (success or the clinic list). */
export function rememberFromAnswer(body: unknown): { token: string; until: string | null } | null {
  const b = body as { data?: Record<string, unknown>; detail?: Record<string, unknown> } & Record<string, unknown>;
  const src = (b?.data ?? b?.detail ?? b) as Record<string, unknown> | undefined;
  const token = src?.remember_token;
  if (typeof token !== 'string' || !token) return null;
  return { token, until: typeof src?.remember_until === 'string' ? (src.remember_until as string) : null };
}

// ------------------------------------------------------------------ reminder and recovery note

const REMINDER_PREFIX = 'av_two_step_reminder:';
const RECOVERY_NOTE_KEY = 'av_two_step_recovery_used';

function todayInIndia(): string {
  return new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' });
}

/** At most once a day per person in this browser. */
export function reminderShownToday(personKey: string): boolean {
  try {
    return window.localStorage.getItem(REMINDER_PREFIX + personKey) === todayInIndia();
  } catch {
    return true; // storage blocked: do not nag
  }
}

export function markReminderShown(personKey: string): void {
  try {
    window.localStorage.setItem(REMINDER_PREFIX + personKey, todayInIndia());
  } catch {
    // nothing to do
  }
}

const REMINDER_OPEN_KEY = 'av_two_step_reminder_open';

/** The reminder stays up across a remount (a redirect inside the CRM) until the person chooses. */
export function reminderOpen(): boolean {
  try {
    return window.sessionStorage.getItem(REMINDER_OPEN_KEY) === '1';
  } catch {
    return false;
  }
}

export function setReminderOpen(value: boolean): void {
  try {
    if (value) window.sessionStorage.setItem(REMINDER_OPEN_KEY, '1');
    else window.sessionStorage.removeItem(REMINDER_OPEN_KEY);
  } catch {
    // nothing to do
  }
}

export function noteRecoveryCodeUsed(value: boolean): void {
  try {
    if (value) window.sessionStorage.setItem(RECOVERY_NOTE_KEY, '1');
    else window.sessionStorage.removeItem(RECOVERY_NOTE_KEY);
  } catch {
    // nothing to do
  }
}

export function recoveryCodeWasUsed(): boolean {
  try {
    return window.sessionStorage.getItem(RECOVERY_NOTE_KEY) === '1';
  } catch {
    return false;
  }
}
