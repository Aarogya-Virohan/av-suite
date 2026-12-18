import { useMutation } from '@tanstack/react-query';
import { apiClient } from '../../lib/api-client';
import { clearStoredTokens, setStoredToken } from '../../lib/auth';
import { asset } from '../../lib/hub';
import { takeDestination } from '../../lib/after-password-change';
import { useAuthStore } from '../../store';

export interface ChangePasswordInput {
  current_password: string;
  new_password: string;
}

/**
 * Pulls the new access token out of the change-password answer. The login
 * answer carries it at the top level or inside `data`; this one may too.
 */
export function tokenFromAnswer(body: unknown): string | null {
  const b = body as { access_token?: unknown; data?: { access_token?: unknown } | null } | null | undefined;
  const token = b?.access_token ?? b?.data?.access_token;
  return typeof token === 'string' && token ? token : null;
}

/**
 * D-045: change or replace the signed-in user's own password. The server
 * raises token_version, so every other session ends and the old token stops
 * working: the new token from the answer replaces it right away.
 */
export function useChangePassword() {
  return useMutation({
    // Passwords are never kept in the query cache after the request ends.
    gcTime: 0,
    mutationFn: async (input: ChangePasswordInput) => {
      const res = await apiClient.post('/auth/change-password', input);
      // AUTH-b: the answer also says whether the clinic asks for two-step setup next.
      const body = res.data as { two_step_setup_required?: unknown; data?: { two_step_setup_required?: unknown } } | undefined;
      const twoStep = body?.data?.two_step_setup_required ?? body?.two_step_setup_required;
      if (typeof twoStep === 'boolean') useAuthStore.getState().setTwoStepSetupRequired(twoStep);
      return tokenFromAnswer(res.data);
    },
    onSuccess: (token) => {
      const store = useAuthStore.getState();
      if (token) {
        const wasForced = store.mustChangePassword;
        setStoredToken(token);
        store.setMustChangePassword(false);
        store.setToken(token);
        // A new staff member who came for a tool (Posture, Psychosocial) goes on to it, patient and
        // way back included. Done here, not in the form: the guard removes the form at once.
        // AUTH-b: two-step setup still due: the kept address waits until that is done too.
        if (wasForced && !store.twoStepSetupRequired && typeof window !== 'undefined') {
          const next = takeDestination();
          if (next) window.location.replace(next);
        }
        return;
      }
      // No new token in the answer: the old one is already void, so sign in again.
      clearStoredTokens();
      store.logout();
      if (typeof window !== 'undefined') window.location.replace(asset('/login'));
    },
  });
}
