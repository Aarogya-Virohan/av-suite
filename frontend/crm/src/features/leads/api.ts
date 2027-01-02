import { useQuery, useMutation, useQueryClient, keepPreviousData } from '@tanstack/react-query';
import { apiClient } from '../../lib/api-client';
import { fetchAllPages, fetchPage, Page } from '../../lib/paged';
import { Lead, LeadStage, Patient } from '../../types/api';
import { normalizePhone } from '../../lib/phone';
import { LeadFormValues } from '../../lib/schemas';
import { PATIENTS_QUERY_KEY } from '../patients/api';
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

/** One lead, read fresh when it is opened. Until the answer is there the row of the list is shown. */
export function useLead(row: Lead) {
  return useQuery<Lead>({
    queryKey: [...LEADS_QUERY_KEY, 'one', row.id],
    queryFn: async () => {
      const res = await apiClient.get(`/leads/${row.id}`);
      return res.data?.data || res.data;
    },
    placeholderData: row,
    staleTime: 0,
  });
}

/** Patients who already have this phone number. Only a hint: on an error there is none. */
export function usePatientsWithPhone(phone: string | null | undefined, enabled = true) {
  const exact = normalizePhone(phone);
  return useQuery<Patient[]>({
    queryKey: [...PATIENTS_QUERY_KEY, 'with-phone', exact],
    queryFn: async () => {
      const res = await apiClient.get('/patients', { params: { search: exact, page: 1, page_size: 100 } });
      const rows: Patient[] = Array.isArray(res.data?.data) ? res.data.data : [];
      // The search also finds numbers that only contain this one.
      return rows.filter((p) => normalizePhone(p.phone) === exact);
    },
    enabled: enabled && !!exact,
    retry: false,
    staleTime: 0,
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

/** The server refused an edit because the lead was changed after this page had read it. */
export const CHANGED_ELSEWHERE_CODE = 'CHANGED_ELSEWHERE';
/** The lead became a patient in the meantime (another tab, another person). */
export const ALREADY_CONVERTED_CODE = 'LEAD_ALREADY_CONVERTED';

/** The fields of a lead the edit form can change; only the changed ones are sent. */
export type LeadChanges = Partial<Pick<Lead, 'name' | 'phone' | 'email' | 'source' | 'stage' | 'notes'>> & {
  lost_reason?: string | null;
  lost_remark?: string | null;
};

export function useUpdateLead() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ lead, changes }: { lead: Lead; changes: LeadChanges }): Promise<Lead> => {
      const res = await apiClient.patch(`/leads/${lead.id}`, { ...changes, expected_updated_at: lead.updated_at });
      return res.data?.data || res.data;
    },
    onSuccess: (saved) => {
      queryClient.setQueryData([...LEADS_QUERY_KEY, 'one', saved.id], saved);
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

/** The new patient: an age or a date of birth (CRM batch 2), and the name as it was checked in the window. */
export type ConvertLeadBody = AgeDobBody & { first_name: string; last_name: string };

export function useConvertLead() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, ...body }: { id: string } & ConvertLeadBody): Promise<{ lead: Lead; patient_id: string }> => {
      const res = await apiClient.post(`/leads/${id}/convert`, body);
      return res.data?.data || res.data;
    },
    // Also after a refusal: the usual one is that the lead is a patient already.
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: LEADS_QUERY_KEY });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: PATIENTS_QUERY_KEY });
    },
  });
}
