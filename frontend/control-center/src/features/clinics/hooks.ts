'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { platformApi } from '@/lib/platform-api';
import { refreshAfterWrite } from '@/lib/refresh-after-write';
import type { ClinicCodeChangeRequest, ClinicOnboardRequest, EntitlementUpdate, OwnerTitleChangeRequest } from '@/lib/platform-api/types';

export const clinicKeys = {
  all: ['clinics'] as const,
  detail: (id: string) => ['clinics', 'detail', id] as const,
};

export function useClinic(id: string) {
  return useQuery({
    queryKey: clinicKeys.detail(id),
    queryFn: async () => (await platformApi().getClinic(id)).data,
  });
}

function useInvalidateAfterChange() {
  const queryClient = useQueryClient();
  return () => refreshAfterWrite(queryClient, [clinicKeys.all, ['organizations'], ['overview'], ['audit-logs']]);
}

export function useClinicTwoStep(clinicId: string, enabled: boolean) {
  return useQuery({
    queryKey: ['clinics', 'two-step', clinicId],
    enabled,
    queryFn: async () => (await platformApi().getClinicTwoStep(clinicId)).data,
  });
}

export function useSetClinicTwoStepMode(clinicId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ mode, reason }: { mode: 'optional' | 'everyone'; reason: string }) =>
      (await platformApi().setClinicTwoStepMode(clinicId, { mode, reason })).data,
    onSuccess: () => refreshAfterWrite(queryClient, [['clinics', 'two-step', clinicId], ['audit-logs']]),
  });
}

export function useResetUserTwoStep(clinicId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ userId, reason }: { userId: string; reason: string }) =>
      (await platformApi().resetUserTwoStep(clinicId, userId, { reason })).data,
    onSuccess: () => refreshAfterWrite(queryClient, [['clinics', 'two-step', clinicId], ['audit-logs']]),
  });
}

export function useSetClinicStatus(id: string) {
  const invalidate = useInvalidateAfterChange();
  return useMutation({
    mutationFn: ({ action, reason }: { action: 'suspend' | 'activate'; reason: string }) =>
      action === 'suspend' ? platformApi().suspendClinic(id, { reason }) : platformApi().activateClinic(id, { reason }),
    onSuccess: invalidate,
  });
}

export function useSetEntitlement(clinicId: string) {
  const invalidate = useInvalidateAfterChange();
  return useMutation({
    mutationFn: async ({ productKey, body }: { productKey: string; body: EntitlementUpdate }) =>
      (await platformApi().setClinicProduct(clinicId, productKey, body)).data,
    onSuccess: invalidate,
  });
}

/**
 * Onboarding and owner reset answer with a temporary password that may be shown
 * once. `gcTime: 0` removes the finished mutation (and its data) from the cache
 * at once, so the password is not kept in query state after the screen takes it.
 */
export function useOnboardClinic() {
  const invalidate = useInvalidateAfterChange();
  return useMutation({
    gcTime: 0,
    mutationFn: async (body: ClinicOnboardRequest) => (await platformApi().onboardClinic(body)).data,
    onSuccess: invalidate,
  });
}

export function useResetOwnerPassword(clinicId: string) {
  const invalidate = useInvalidateAfterChange();
  return useMutation({
    gcTime: 0,
    mutationFn: async () => (await platformApi().resetOwnerPassword(clinicId)).data,
    onSuccess: invalidate,
  });
}

export function useSetOwnerTitle(clinicId: string) {
  const invalidate = useInvalidateAfterChange();
  return useMutation({
    mutationFn: async (body: OwnerTitleChangeRequest) => (await platformApi().setOwnerTitle(clinicId, body)).data,
    onSuccess: invalidate,
  });
}

export function useChangeClinicCode(clinicId: string) {
  const invalidate = useInvalidateAfterChange();
  return useMutation({
    mutationFn: async (body: ClinicCodeChangeRequest) => (await platformApi().changeClinicCode(clinicId, body)).data,
    onSuccess: invalidate,
  });
}
