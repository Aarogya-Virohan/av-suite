import { useQuery } from '@tanstack/react-query';
import { apiClient } from '../../lib/api-client';
import { AuditLog } from '../../types/api';
import type { AuditQuery } from './filters';

export const AUDIT_LOGS_QUERY_KEY = ['audit-logs'];

export interface AuditPerson {
  id: string;
  name: string;
  /** False for somebody who no longer works in this clinic. */
  is_member: boolean;
}

export interface AuditPage {
  data: AuditLog[];
  /** `patient` comes with a patient filter: "Name (Patient ID)", null when there is no such patient. */
  meta: { total?: number; patient?: string | null };
}

/** One page of the log, newest first. Rows that only say a record was opened are asked for separately. */
export function useAuditLogs(page: number, pageSize: number, filters: AuditQuery) {
  return useQuery({
    // The filters are part of the key: an answer is only ever shown for the filters it was asked with.
    queryKey: [...AUDIT_LOGS_QUERY_KEY, { page, pageSize, ...filters }],
    queryFn: async ({ signal }) => {
      const res = await apiClient.get('/audit', {
        params: { offset: (page - 1) * pageSize, limit: pageSize, include_opened: false, ...filters },
        signal,
      });
      return res.data as AuditPage;
    },
    // What was done a minute ago must be in it.
    staleTime: 0,
  });
}

/** Everybody who did something here, also those who have left. */
export function useAuditPeople() {
  return useQuery({
    queryKey: [...AUDIT_LOGS_QUERY_KEY, 'people'],
    queryFn: async () => {
      const res = await apiClient.get('/audit/people');
      return res.data.data as AuditPerson[];
    },
  });
}
