import { useQuery } from '@tanstack/react-query';
import { apiClient } from '../../lib/api-client';
import { AuditLog } from '../../types/api';

export const AUDIT_LOGS_QUERY_KEY = ['audit-logs'];

export function useAuditLogs(
  page = 1,
  page_size = 50,
  user_id?: string | null,
  enabled = true,
  /** Allowlisted key: created, action, entity. */
  sort?: { sort: string; order: 'asc' | 'desc' },
  /** `key` = the short default view, filtered by the server so paging stays right. */
  view: 'key' | 'all' = 'all',
) {
  return useQuery({
    queryKey: [...AUDIT_LOGS_QUERY_KEY, { page, page_size, user_id, sort, view }],
    queryFn: async () => {
      const params: any = { offset: (page - 1) * page_size, limit: page_size, view };
      if (user_id) params.user_id = user_id;
      if (sort) {
        params.sort = sort.sort;
        params.order = sort.order;
      }
      
      const res = await apiClient.get('/audit', {
        params,
      });
      return res.data as { data: AuditLog[]; meta: any };
    },
    enabled,
  });
}
