'use client';

import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { platformApi } from '@/lib/platform-api';
import type { DecideRefundRequest, PaymentListParams, RefundRequest } from '@/lib/platform-api/types';
import { refreshAfterWrite } from '@/lib/refresh-after-write';

const paymentKeys = {
  all: ['payments'] as const,
  list: (params: PaymentListParams) => ['payments', 'list', params] as const,
  detail: (id: string) => ['payments', 'detail', id] as const,
};

export const usePayments = (params: PaymentListParams) =>
  useQuery({ queryKey: paymentKeys.list(params), queryFn: () => platformApi().listPayments(params), placeholderData: keepPreviousData });

export const usePayment = (id: string) =>
  useQuery({ queryKey: paymentKeys.detail(id), queryFn: async () => (await platformApi().getPayment(id)).data, staleTime: 0 });

/** Refreshes also after an error: the refund may exist although the answer was lost. */
function useAfterRefund() {
  const queryClient = useQueryClient();
  return () => refreshAfterWrite(queryClient, [paymentKeys.all, ['clinics'], ['audit-logs']]);
}

export function useRefund(id: string) {
  const refresh = useAfterRefund();
  return useMutation({ mutationFn: async (body: RefundRequest) => (await platformApi().refundPayment(id, body)).data, onSettled: refresh });
}

export function useCheckWaitingRefund(id: string) {
  const refresh = useAfterRefund();
  return useMutation({ mutationFn: async (refundId: string) => (await platformApi().checkWaitingRefund(id, refundId)).data, onSettled: refresh });
}

export function useDecideRefund(id: string) {
  const refresh = useAfterRefund();
  return useMutation({
    mutationFn: async ({ refundId, ...body }: DecideRefundRequest & { refundId: string }) => (await platformApi().decideRefund(id, refundId, body)).data,
    onSettled: refresh,
  });
}

export function useStopAutoDebit(id: string) {
  const refresh = useAfterRefund();
  return useMutation({ mutationFn: async (reason: string) => (await platformApi().stopAutoDebit(id, { reason })).data, onSettled: refresh });
}
