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

export type TwoStepPolicy = 'optional' | 'admins' | 'everyone';

export interface TwoStepStatus {
  on: boolean;
  on_since: string | null;
  recovery_codes_left: number;
  available: boolean;
  required_here: boolean;
  setup_required: boolean;
  clinic_policy: TwoStepPolicy;
  can_change_policy: boolean;
}

export const POLICY_LABEL: Record<TwoStepPolicy, string> = {
  optional: 'Each person decides',
  admins: 'Admins must use it',
  everyone: 'Everyone must use it',
};

export const POLICY_HINT: Record<TwoStepPolicy, string> = {
  optional: 'Anyone can turn it on in My account. Nobody is asked to.',
  admins: 'Admins set it up at their next sign-in. Therapists and front desk sign in as today.',
  everyone: 'Every staff member sets it up at their next sign-in and enters a code each time they sign in.',
};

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

export function useDisableTwoStep() {
  const qc = useQueryClient();
  const applyToken = useNewToken();
  return useMutation({
    gcTime: 0,
    mutationFn: async (input: ConfirmInput) => (await apiClient.post('/two-step/disable', input)).data,
    onSuccess: (body) => {
      applyToken(body);
      void qc.invalidateQueries({ queryKey: STATUS_KEY });
    },
  });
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

export function useSetPolicy() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (policy: TwoStepPolicy) => (await apiClient.put('/two-step/policy', { policy })).data,
    onSuccess: () => void qc.invalidateQueries({ queryKey: STATUS_KEY }),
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
