import { useQuery, useMutation, useQueryClient, keepPreviousData } from '@tanstack/react-query';
import { apiClient } from '../../lib/api-client';
import { fetchAllPages, fetchPage, Page } from '../../lib/paged';
import { Lead, LeadStage } from '../../types/api';
import { LeadFormValues } from '../../lib/schemas';
import type { AgeDobBody } from '../patients/ageDob';
import type { LeadExportFilters } from './export';

export const LEADS_QUERY_KEY = ['leads'];

/**
 * Tells the clinic audit log that a leads CSV was downloaded. The file is
 * already on the user's device, so a failure here is not shown to them.
 */
export async function logLeadExport(rowCount: number, filters: LeadExportFilters): Promise<void> {
  try {
    await apiClient.post('/leads/export-log', { row_count: rowCount, ...filters });
  } catch (err) {
    console.error('Lead export was not recorded in the audit log', err);
  }
}

/** Every lead (all pages), for the board, the stage counts, the monthly table and the CSV. */
export function useLeads(stage?: LeadStage, enabled = true) {
  return useQuery<Lead[]>({
    queryKey: [...LEADS_QUERY_KEY, 'all', { stage }],
    queryFn: () => fetchAllPages<Lead>('/leads', { stage }),
    enabled,
  });
}

/** One page of leads (newest first unless sorted), with the server's total. Search runs on the server. */
export function useLeadsPage(
  {
    page,
    pageSize,
    search,
    sort,
    order,
    filters,
  }: {
    page: number;
    pageSize: number;
    search?: string;
    /** Allowlisted key: created, modified, name, stage, source, assignee. */
    sort?: string;
    order?: 'asc' | 'desc';
    /** stage, source, assigned_to, start_date, end_date. */
    filters?: Record<string, string | undefined>;
  },
  enabled = true,
) {
  return useQuery<Page<Lead>>({
    queryKey: [...LEADS_QUERY_KEY, 'page', { page, pageSize, search: search || '', sort, order, filters: filters ?? {} }],
    queryFn: () =>
      fetchPage<Lead>('/leads', { search: search?.trim(), sort, order, ...(filters ?? {}) }, (page - 1) * pageSize, pageSize),
    placeholderData: keepPreviousData,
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
