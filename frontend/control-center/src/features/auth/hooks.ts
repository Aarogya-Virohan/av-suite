'use client';

import { useRouter } from 'next/navigation';
import { useMutation } from '@tanstack/react-query';
import { toast } from 'sonner';
import { platformApi } from '@/lib/platform-api';
import type { ChangePasswordRequest, LoginRequest, MfaRequest } from '@/lib/platform-api/types';
import { useSession } from '@/store/session';

export function useLogin() {
  return useMutation({
    mutationFn: async (body: LoginRequest) => (await platformApi().login(body)).data,
  });
}

export function useVerifyMfa() {
  const signIn = useSession((s) => s.signIn);
  return useMutation({
    mutationFn: async (body: MfaRequest) => (await platformApi().verifyMfa(body)).data,
    onSuccess: (result) => signIn(result.access_token, result.operator, result.expires_in),
  });
}

/**
 * Replaces the session with the fresh token the server returns; the old token no
 * longer works. The follow-up lives here, not in the screen: once the new session
 * is stored the console swaps its frame and the screen unmounts, and a callback
 * given to mutate() would no longer run.
 */
export function useChangePassword() {
  const router = useRouter();
  const signIn = useSession((s) => s.signIn);
  return useMutation({
    mutationFn: async (body: ChangePasswordRequest) => (await platformApi().changePassword(body)).data,
    onSuccess: (result) => {
      const wasForced = !!useSession.getState().operator?.must_change_password;
      signIn(result.access_token, result.operator, result.expires_in);
      toast.success('Your password has been updated');
      // After the first change the console opens as usual; otherwise the person stays on the screen.
      if (wasForced) router.replace('/overview');
    },
  });
}
