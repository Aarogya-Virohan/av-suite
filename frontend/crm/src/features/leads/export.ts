/*
 * The leads CSV holds exactly what the screen shows (S3). The list view is
 * filtered and sorted by the server, so its export reads every page of that
 * same query. The board only has the search box, so its export is the cards
 * on it. The same filters go into the clinic's audit log.
 */
import { fetchAllPages } from '../../lib/paged';
import type { Lead } from '../../types/api';

export const LEAD_FILTER_KEYS = ['stage', 'source', 'assigned_to', 'start_date', 'end_date'] as const;

export type LeadExportFilters = Partial<Record<(typeof LEAD_FILTER_KEYS)[number] | 'search', string>>;

/** The filters that are on for the view the user is looking at. */
export function leadExportFilters(
  view: 'list' | 'kanban',
  search: string,
  filters: Record<string, string | undefined>,
): LeadExportFilters {
  const out: LeadExportFilters = {};
  const text = search.trim().slice(0, 200);
  if (text) out.search = text;
  if (view === 'list') {
    for (const key of LEAD_FILTER_KEYS) if (filters[key]) out[key] = filters[key];
  }
  return out;
}

/** Every lead the filtered list holds, across all its pages, in the list's order. */
export function fetchFilteredLeads(filters: LeadExportFilters, sort: string, order: string): Promise<Lead[]> {
  return fetchAllPages<Lead>('/leads', { ...filters, sort, order });
}
