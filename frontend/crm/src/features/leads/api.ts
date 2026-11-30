import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../../lib/api-client';
import { Lead, LeadStage } from '../../types/api';
import { LeadFormValues } from '../../lib/schemas';
import type { AgeDobBody } from '../patients/ageDob';

export const LEADS_QUERY_KEY = ['leads'];

export function useLeads(stage?: LeadStage, enabled = true) {
  return useQuery<Lead[]>({
    queryKey: [...LEADS_QUERY_KEY, { stage }],
    queryFn: async () => {
      const res = await apiClient.get('/leads', {
        // Without a limit the API returns its default of 100, so later leads
        // never showed. 500 is the backend maximum (Decisions.md L-40).
        params: { limit: 500, ...(stage ? { stage } : {}) },
      });
      if (Array.isArray(res.data)) return res.data;
      if (res.data?.items && Array.isArray(res.data.items)) return res.data.items;
      if (res.data?.data) {
        if (Array.isArray(res.data.data)) return res.data.data;
        if (Array.isArray(res.data.data.items)) return res.data.data.items;
      }
      return [];
    },
    enabled,
  });
}

export function useCreateLead() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (values: LeadFormValues & { lost_reason?: string | null; lost_remark?: string | null }) => {
      const res = await apiClient.post('/leads', values);
      return res.data?.data || res.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: LEADS_QUERY_KEY });
    },
  });
}

export function useUpdateLeadStage() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({
      id,
      stage,
      lost_reason,
      lost_remark,
    }: {
      id: string;
      stage: LeadStage;
      lost_reason?: string | null;
      lost_remark?: string | null;
    }) => {
      // Leaving "lost" clears the reason on the server (D-026); it is only sent when moving to lost.
      const body = stage === 'lost' ? { stage, lost_reason, lost_remark } : { stage };
      const res = await apiClient.patch(`/leads/${id}`, body);
      return res.data?.data || res.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: LEADS_QUERY_KEY });
    },
  });
}

export function useConvertLead() {
  const queryClient = useQueryClient();
  return useMutation({
    // CRM batch 2: the new patient needs an age or a date of birth.
    mutationFn: async ({ id, ...body }: { id: string } & AgeDobBody) => {
      const res = await apiClient.post(`/leads/${id}/convert`, body);
      return res.data?.data || res.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: LEADS_QUERY_KEY });
    },
  });
}
