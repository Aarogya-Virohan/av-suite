import { beforeEach, describe, expect, it, vi } from 'vitest';
import { apiClient } from '../../lib/api-client';
import { logLeadExport } from './api';
import { fetchFilteredLeads, leadExportFilters } from './export';

const filters = { stage: 'qualified', source: 'referral', assigned_to: 'u-1', start_date: '2026-12-01', end_date: '2026-12-05' };

describe('leads CSV export follows the screen (S3)', () => {
  beforeEach(() => vi.restoreAllMocks());

  it('takes every filter of the list view, with the search text trimmed', () => {
    expect(leadExportFilters('list', '  knee  ', filters)).toEqual({ search: 'knee', ...filters });
    expect(leadExportFilters('list', '   ', { stage: '', source: undefined })).toEqual({});
  });

  it('takes only the search on the board, which shows no other filter', () => {
    expect(leadExportFilters('kanban', 'knee', filters)).toEqual({ search: 'knee' });
  });

  it('reads every page of the filtered list in its sort order', async () => {
    const rows = Array.from({ length: 501 }, (_, i) => ({ id: String(i) }));
    const get = vi.spyOn(apiClient, 'get').mockImplementation(async (_url, config) => {
      const { offset, limit } = config!.params as { offset: number; limit: number };
      return { data: { items: rows.slice(offset, offset + limit), total: rows.length } } as any;
    });
    const found = await fetchFilteredLeads({ search: 'knee', stage: 'qualified' }, 'name', 'asc');
    expect(found).toHaveLength(501);
    expect(get.mock.calls.map((c) => c[1]!.params as unknown)).toEqual([
      { search: 'knee', stage: 'qualified', sort: 'name', order: 'asc', offset: 0, limit: 500 },
      { search: 'knee', stage: 'qualified', sort: 'name', order: 'asc', offset: 500, limit: 500 },
    ]);
  });

  it('sends the same filters to the audit log', async () => {
    const post = vi.spyOn(apiClient, 'post').mockResolvedValue({ data: { logged: true } } as any);
    await logLeadExport(3, { search: 'knee', ...filters });
    expect(post).toHaveBeenCalledWith('/leads/export-log', { row_count: 3, search: 'knee', ...filters });
  });
});
