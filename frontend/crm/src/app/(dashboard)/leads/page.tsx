'use client';

import React, { useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { AppShell } from '../../../components/layout/AppShell';
import { orderForSort, useListState, type ListStateConfig } from '../../../lib/list-state';
import { DateRangeFilter, FilterSelect, ListToolbar, SortControl } from '../../../components/ui/ListControls';
import { useAssignableTherapists } from '../../../features/appointments/api';
import {
  ALREADY_CONVERTED_CODE,
  LEADS_QUERY_KEY,
  logLeadExport,
  useConvertLead,
  useLeads,
  useLeadsPage,
  useUpdateLeadStage,
  type ConvertLeadBody,
} from '../../../features/leads/api';
import { AddLeadSlideOver } from '../../../features/leads/components/AddLeadSlideOver';
import { ConvertLeadSlideOver } from '../../../features/leads/components/ConvertLeadSlideOver';
import { LeadDetailSlideOver } from '../../../features/leads/components/LeadDetailSlideOver';
import { LoadError } from '../../../features/leads/components/LoadError';
import { LostReasonSlideOver } from '../../../features/leads/components/LostReasonSlideOver';
import { lostReasonLabel } from '../../../features/leads/lostReasons';
import { formatCreated, isActiveLead, isConverted, isLost } from '../../../features/leads/leadView';
import { Lead, LeadStage } from '../../../types/api';
import { Plus, UserCheck, Phone, Mail, Search, List, LayoutGrid, CalendarClock, Loader2, Download, BarChart3 } from 'lucide-react';
import { downloadCsv, leadsToCsv, monthlyLeadCounts } from '../../../features/leads/report';
import { fetchFilteredLeads, leadExportFilters } from '../../../features/leads/export';
import { localToday } from '../../../lib/datetime';
import { toast } from 'sonner';
import { canAccessModule, hasCapability, usePermissionSubscription } from '../../../config/permissions';
import { AccessRestricted } from '../../../components/ui/AccessRestricted';
import { PaginationBar } from '../../../components/ui/PaginationBar';
import { cardTable } from '../../../components/ui/card-table';
import { narrowCards } from '../../../features/leads/narrowCards';
import {
  Avatar,
  Badge,
  type BadgeTone,
  Button,
  Card,
  PageHeader,
  SegmentGroup,
  SegmentTab,
} from '../../../components/ui/brand';
import { cn } from '../../../lib/cn';
import { displayPhone, phoneMatchesQuery } from '../../../lib/phone';
import { apiErrorCode } from '../../../lib/api-client';

const STAGES: { key: LeadStage; label: string; tone: BadgeTone; dot: string }[] = [
  { key: 'new', label: 'New', tone: 'info', dot: 'bg-info' },
  { key: 'contacted', label: 'Contacted', tone: 'warn', dot: 'bg-warn' },
  { key: 'qualified', label: 'Qualified', tone: 'active', dot: 'bg-logo-teal' },
  { key: 'converted', label: 'Converted', tone: 'ok', dot: 'bg-fresh' },
  { key: 'lost', label: 'Lost', tone: 'neutral', dot: 'bg-slate-400' },
];

const STAGE_SELECT: Record<LeadStage, string> = {
  new: 'border-info/25 bg-info-wash text-info',
  contacted: 'border-warn/25 bg-warn-wash text-warn',
  qualified: 'border-logo-teal/30 bg-logo-teal-wash text-logo-teal-ink',
  converted: 'border-ok/25 bg-ok-wash text-ok',
  lost: 'border-line bg-slate-100 text-slate-600',
};

const sourceLabel = (source: string | null | undefined) => (source ? source.replace(/_/g, ' ') : null);

const LEAD_LIST: ListStateConfig = {
  sorts: ['created', 'modified', 'name', 'stage', 'source', 'assignee'],
  defaultSort: 'created',
  defaultOrder: 'desc',
  orderFor: { created: 'desc', modified: 'desc', name: 'asc', stage: 'asc', source: 'asc', assignee: 'asc' },
  filters: {
    stage: ['new', 'contacted', 'qualified', 'converted', 'lost'],
    source: ['website', 'referral', 'social_media', 'walk_in', 'advertisement', 'other'],
    assigned_to: null,
    start_date: null,
    end_date: null,
  },
  pageSizes: [10, 25, 50, 100],
  defaultSize: 25,
};
const LEAD_SOURCE_OPTIONS = [
  { value: 'website', label: 'Website' },
  { value: 'referral', label: 'Referral' },
  { value: 'social_media', label: 'Social media' },
  { value: 'walk_in', label: 'Walk in' },
  { value: 'advertisement', label: 'Advertisement' },
  { value: 'other', label: 'Other' },
];
const LEAD_SORT_OPTIONS = [
  { value: 'created', label: 'Date created' },
  { value: 'modified', label: 'Date modified' },
  { value: 'name', label: 'Name' },
  { value: 'stage', label: 'Stage' },
  { value: 'source', label: 'Source' },
  { value: 'assignee', label: 'Assigned to' },
];

// A number of the monthly table: in a narrow box it stands under its own label.
const monthCell =
  '@max-[560px]:p-0 @max-[560px]:text-left @max-[560px]:before:block @max-[560px]:before:text-[11px] @max-[560px]:before:font-medium @max-[560px]:before:text-muted @max-[560px]:before:content-[attr(data-label)]';

// useSearchParams (sort, filters and page live in the URL) needs a Suspense boundary.
export default function LeadsPage() {
  return (
    <React.Suspense fallback={null}>
      <LeadsPageContent />
    </React.Suspense>
  );
}

function LeadsPageContent() {
  usePermissionSubscription(); // see Decisions.md D-013
  const hasAccess = canAccessModule('leads');
  const canCreateLead = hasCapability('leads.create');
  const canConvertLead = hasCapability('leads.convert');
  const canEditLead = hasCapability('leads.edit');
  const canExportLeads = hasCapability('leads.export');

  const allLeads = useLeads(undefined, hasAccess);
  const { data: leads = [], isPending: isLoading } = allLeads;
  const queryClient = useQueryClient();
  const updateStage = useUpdateLeadStage();
  const convertLead = useConvertLead();

  const [isAddOpen, setIsAddOpen] = useState(false);
  const [viewMode, setViewMode] = useState<'list' | 'kanban'>('list');
  const list = useListState(LEAD_LIST);
  const { state: listState } = list;
  const [searchQuery, setSearchQuery] = useState(listState.q);
  const [showMonthly, setShowMonthly] = useState(false);
  const [isExporting, setIsExporting] = useState(false);
  // The list view is server-paged (newest first) and searches on the server, so
  // it reaches every lead. The board, stage counts, monthly table and CSV need
  // the whole set and use `leads` above, which now reads every page.
  const serverSearch = listState.q;
  // The search box is typed locally (the board filters on it too); the list
  // gets it, debounced, through the URL, and a new term goes back to page 1.
  useEffect(() => {
    const t = setTimeout(() => list.update({ q: searchQuery.trim() }), 400);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchQuery]);
  const pageQuery = useLeadsPage(
    {
      page: listState.page,
      pageSize: listState.size,
      search: serverSearch,
      sort: listState.sort,
      order: listState.order,
      filters: listState.filters,
    },
    hasAccess && viewMode === 'list',
  );
  const { data: assignees = [] } = useAssignableTherapists(hasAccess);
  const pageLeads = pageQuery.data?.items ?? [];
  // Lead waiting for a lost reason before its stage changes (D-026).
  const [lostLead, setLostLead] = useState<Lead | null>(null);

  // Lead waiting for a checked name and an age or date of birth before it becomes a patient (CRM batch 2).
  const [convertTarget, setConvertTarget] = useState<Lead | null>(null);
  // Lead opened to be read, and the version of it that is being edited.
  const [openLead, setOpenLead] = useState<Lead | null>(null);
  const [editLead, setEditLead] = useState<Lead | null>(null);
  // A double click sends once; the state of the button comes one render too late for that.
  const converting = useRef(false);

  const handleConvert = async (lead: Lead, body: ConvertLeadBody) => {
    if (converting.current) return;
    converting.current = true;
    try {
      await convertLead.mutateAsync({ id: lead.id, ...body });
      toast.success(`Lead ${lead.name} converted to Patient successfully!`);
      setConvertTarget(null);
    } catch (err: any) {
      console.error(err);
      toast.error(err?.message || 'Failed to convert lead');
      if (apiErrorCode(err) === ALREADY_CONVERTED_CODE) {
        // Somebody was faster: show the lead, which leads to the patient.
        setConvertTarget(null);
        setOpenLead(lead);
      }
    } finally {
      converting.current = false;
    }
  };

  const handleStageChange = async (lead: Lead, newStage: LeadStage) => {
    if (newStage === 'lost') {
      setLostLead(lead);
      return;
    }
    // Only making the patient converts a lead. The list keeps the old stage until then.
    if (newStage === 'converted') {
      setConvertTarget(lead);
      return;
    }
    try {
      await updateStage.mutateAsync({ id: lead.id, stage: newStage });
      toast.success('Lead stage updated');
    } catch (err: any) {
      console.error(err);
      toast.error(err?.message || 'Failed to update lead stage');
    }
  };

  const handleLostSave = async (reason: string, remark: string) => {
    if (!lostLead) return;
    try {
      await updateStage.mutateAsync({
        id: lostLead.id,
        stage: 'lost',
        lost_reason: reason,
        lost_remark: remark ? remark : null,
      });
      toast.success(lostLead.stage === 'lost' ? 'Lost reason updated' : 'Lead marked as lost');
      setLostLead(null);
    } catch (err: any) {
      console.error(err);
      toast.error(err?.message || 'Failed to save the lost reason');
    }
  };

  const lostReasonNote = (lead: Lead) =>
    isLost(lead) && lead.lost_reason ? (
      <button
        type="button"
        onClick={() => canEditLead && setLostLead(lead)}
        disabled={!canEditLead}
        title={lead.lost_remark || (canEditLead ? 'Edit lost reason' : undefined)}
        className="mt-1 block max-w-[220px] truncate text-left text-[11.5px] max-md:min-h-10 text-muted enabled:cursor-pointer enabled:hover:text-ink enabled:hover:underline"
      >
        {lostReasonLabel(lead.lost_reason)}
        {lead.lost_remark ? `: ${lead.lost_remark}` : ''}
      </button>
    ) : isLost(lead) && canEditLead ? (
      <button
        type="button"
        onClick={() => setLostLead(lead)}
        className="mt-1 block cursor-pointer text-[11.5px] font-semibold text-grove hover:underline max-md:min-h-10"
      >
        Add reason
      </button>
    ) : null;

  if (!hasAccess) {
    // AccessRestricted renders its own AppShell.
    return <AccessRestricted />;
  }

  const filteredLeads = leads.filter((lead) => {
    if (!searchQuery) return true;
    const q = searchQuery.toLowerCase();
    return (
      lead.name.toLowerCase().includes(q) ||
      phoneMatchesQuery(lead.phone, q) ||
      lead.phone.includes(q) ||
      (lead.email && lead.email.toLowerCase().includes(q))
    );
  });

  // The CSV holds what the current view shows (S3), and the audit log gets the same filters.
  const handleExport = async () => {
    setIsExporting(true);
    try {
      const filters = leadExportFilters(viewMode, searchQuery, listState.filters);
      const rows = viewMode === 'list' ? await fetchFilteredLeads(filters, listState.sort, listState.order) : filteredLeads;
      if (rows.length === 0) {
        toast.info('No leads match your search or filters, so there is nothing to export.');
        return;
      }
      downloadCsv(`leads-${localToday()}.csv`, leadsToCsv(rows));
      void logLeadExport(rows.length, filters);
    } catch (err) {
      console.error(err);
      toast.error('The file could not be prepared. Please try again.');
    } finally {
      setIsExporting(false);
    }
  };

  const stageCounts = STAGES.map((stage) => ({
    ...stage,
    count: leads.filter((l) => l.stage === stage.key).length,
  }));

  // "Converted" is a choice only where the Convert button is one; a converted lead still shows it.
  const stageOptions = (lead: Lead) =>
    STAGES.filter((s) => s.key !== 'converted' || lead.stage === 'converted' || (canConvertLead && isActiveLead(lead)));

  const stageSelect = (lead: Lead, compact = false) => (
    <select
      aria-label={`Stage for ${lead.name}`}
      value={lead.stage}
      onChange={(e) => handleStageChange(lead, e.target.value as LeadStage)}
      disabled={!canEditLead || isConverted(lead)}
      className={cn(
        'cursor-pointer rounded-lg border font-semibold focus:outline-none focus:ring-2 focus:ring-grove/20 disabled:cursor-not-allowed disabled:opacity-60',
        compact ? 'h-8 min-w-0 flex-1 px-2 text-[11.5px]' : 'h-9 px-3 text-xs',
        'max-md:h-10',
        STAGE_SELECT[lead.stage] ?? STAGE_SELECT.lost,
      )}
    >
      {stageOptions(lead).map((s) => (
        <option key={s.key} value={s.key}>
          {s.label}
        </option>
      ))}
    </select>
  );

  const convertButton = (lead: Lead, compact = false) => (
    <button
      onClick={() => setConvertTarget(lead)}
      className={cn(
        'inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-ok-wash font-semibold text-ok transition-colors hover:bg-[#d3eedc]',
        compact ? 'h-8 px-2.5 text-[11.5px]' : 'h-9 px-3 text-xs',
        'max-md:h-10',
      )}
    >
      <UserCheck className="h-3.5 w-3.5" />
      <span>Convert</span>
    </button>
  );

  // The name opens the lead (list and board).
  const leadName = (lead: Lead, className: string) => (
    <button
      type="button"
      onClick={() => setOpenLead(lead)}
      className={cn('cursor-pointer text-left font-semibold text-ink [overflow-wrap:anywhere] hover:text-grove hover:underline', className)}
    >
      {lead.name.trim() || 'No name'}
    </button>
  );

  return (
    <AppShell>
      <div className="space-y-6">
        <PageHeader
          title="Patient Leads"
          subtitle="Track and convert prospective patients"
          actions={
            <>
              {leads.length > 0 && (
                <>
                  <Button variant="secondary" onClick={() => setShowMonthly((v) => !v)} aria-pressed={showMonthly}>
                    <BarChart3 className="h-4 w-4" />
                    <span className="sr-only sm:not-sr-only">Monthly</span>
                  </Button>
                  {canExportLeads && (
                    <Button
                      variant="secondary"
                      onClick={handleExport}
                      disabled={isExporting}
                      aria-label="Export CSV"
                      title="Download the leads that match this view as a CSV file (opens in Excel)"
                    >
                      {isExporting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />}
                      <span className="hidden sm:inline">Export CSV</span>
                    </Button>
                  )}
                </>
              )}
              <SegmentGroup>
                <SegmentTab active={viewMode === 'list'} onClick={() => setViewMode('list')} icon={List}>
                  <span className="sr-only sm:not-sr-only">List</span>
                </SegmentTab>
                <SegmentTab active={viewMode === 'kanban'} onClick={() => setViewMode('kanban')} icon={LayoutGrid}>
                  <span className="sr-only sm:not-sr-only">Kanban</span>
                </SegmentTab>
              </SegmentGroup>
              {canCreateLead && (
                <Button onClick={() => setIsAddOpen(true)} aria-label="Add lead">
                  <Plus className="h-4 w-4" />
                  <span className="hidden sm:inline">Add Lead</span>
                </Button>
              )}
            </>
          }
        />

        {/* Stage summary + search */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="relative w-full max-w-sm">
            <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              placeholder="Search by name, phone, or email..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="h-10 w-full rounded-[10px] border border-line bg-card pl-9 pr-4 text-sm text-ink placeholder:text-slate-400 transition-colors focus:border-grove focus:outline-none focus:ring-2 focus:ring-grove/15 dark:border-slate-800 dark:bg-slate-900 dark:text-white"
            />
          </div>
          {!isLoading && leads.length > 0 && (
            <div className="flex flex-wrap items-center gap-2">
              {stageCounts.map((stage) => (
                <span
                  key={stage.key}
                  className="inline-flex items-center gap-1.5 rounded-full border border-line bg-card px-2.5 py-1 text-xs font-medium text-ink-2"
                >
                  <span className={cn('h-2 w-2 rounded-full', stage.dot)} aria-hidden="true" />
                  {stage.label}
                  <span className="font-bold tabular-nums text-ink">{stage.count}</span>
                </span>
              ))}
            </div>
          )}
        </div>

        {showMonthly && allLeads.data && (
          <Card className="overflow-hidden">
            <div className="flex items-center justify-between border-b border-line px-5 py-3">
              <h2 className="font-display text-[15px] font-bold text-ink">Leads by month</h2>
              <span className="text-xs text-muted">Last 6 months, by date added</span>
            </div>
            <div className="@container">
              <table role="table" className="w-full text-sm @max-[560px]:block">
                <thead role="rowgroup" className="@max-[560px]:sr-only">
                  <tr role="row" className="text-left text-[11px] font-bold uppercase tracking-wider text-muted">
                    <th role="columnheader" className="px-5 py-2.5">Month</th>
                    <th role="columnheader" className="px-5 py-2.5 text-right">New leads</th>
                    <th role="columnheader" className="px-5 py-2.5 text-right">Converted</th>
                    <th role="columnheader" className="px-5 py-2.5 text-right">Lost</th>
                    <th role="columnheader" className="px-5 py-2.5 text-right">Still open</th>
                    <th role="columnheader" className="px-5 py-2.5 text-right">Conversion</th>
                  </tr>
                </thead>
                <tbody role="rowgroup" className="divide-y divide-line @max-[560px]:block">
                  {monthlyLeadCounts(leads).map((m) => (
                    <tr key={m.key} role="row" className="@max-[560px]:grid @max-[560px]:grid-cols-3 @max-[560px]:gap-x-3 @max-[560px]:gap-y-2 @max-[560px]:px-5 @max-[560px]:py-3">
                      <td role="cell" className="px-5 py-2.5 font-semibold text-ink @max-[560px]:col-span-3 @max-[560px]:p-0">{m.label}</td>
                      <td role="cell" data-label="New leads" className={cn(monthCell, 'px-5 py-2.5 text-right tabular-nums')}>{m.total}</td>
                      <td role="cell" data-label="Converted" className={cn(monthCell, 'px-5 py-2.5 text-right tabular-nums text-ok')}>{m.converted}</td>
                      <td role="cell" data-label="Lost" className={cn(monthCell, 'px-5 py-2.5 text-right tabular-nums text-danger')}>{m.lost}</td>
                      <td role="cell" data-label="Still open" className={cn(monthCell, 'px-5 py-2.5 text-right tabular-nums')}>{m.open}</td>
                      <td role="cell" data-label="Conversion" className={cn(monthCell, 'px-5 py-2.5 text-right tabular-nums text-muted')}>
                        {m.total ? `${Math.round((m.converted / m.total) * 100)}%` : '-'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        )}

        {/* An error with older rows on the screen keeps the rows; without any it is said, never shown as "no leads". */}
        {(viewMode === 'list' ? pageQuery.isPending : isLoading) ? (
          <Card className="flex h-64 items-center justify-center">
            <Loader2 className="h-6 w-6 animate-spin text-grove" aria-label="Loading leads" />
          </Card>
        ) : viewMode === 'kanban' && !allLeads.data ? (
          <Card>
            <LoadError what="leads" onRetry={() => allLeads.refetch()} retrying={allLeads.isFetching} />
          </Card>
        ) : viewMode === 'list' ? (
          /* List View (Default) */
          <Card className="overflow-hidden">
            <div className="border-b border-line p-4">
              <ListToolbar active={list.active} onClear={list.clear}>
                <SortControl
                  options={LEAD_SORT_OPTIONS}
                  sort={listState.sort}
                  order={listState.order}
                  onChange={(sort, order) =>
                    list.update({ sort, order: sort === listState.sort ? order : orderForSort(LEAD_LIST, sort) })
                  }
                />
                <FilterSelect
                  label="Stage"
                  value={listState.filters.stage ?? ''}
                  options={STAGES.map((st) => ({ value: st.key, label: st.label }))}
                  allLabel="All stages"
                  onChange={(v) => list.update({ filters: { stage: v } })}
                />
                <FilterSelect
                  label="Source"
                  value={listState.filters.source ?? ''}
                  options={LEAD_SOURCE_OPTIONS}
                  allLabel="All sources"
                  onChange={(v) => list.update({ filters: { source: v } })}
                />
                {/* Without staff names (no Appointments access) there is nothing to choose. */}
                {assignees.length > 0 && (
                  <FilterSelect
                    label="Assigned to"
                    value={listState.filters.assigned_to ?? ''}
                    options={assignees.map((t) => ({ value: t.id, label: t.name }))}
                    allLabel="Everyone"
                    onChange={(v) => list.update({ filters: { assigned_to: v } })}
                  />
                )}
                <DateRangeFilter
                  label="Created"
                  from={listState.filters.start_date ?? ''}
                  to={listState.filters.end_date ?? ''}
                  onChange={(r) => list.update({ filters: { start_date: r.from, end_date: r.to } })}
                />
              </ListToolbar>
            </div>
            <div className="@container overflow-x-auto">
              <table role="table" className={cn('w-full border-collapse text-left', cardTable.table, narrowCards.table)}>
                <thead role="rowgroup" className={cn(cardTable.thead, narrowCards.thead)}>
                  <tr role="row" className="border-b border-line bg-canvas/60 dark:border-slate-800 dark:bg-slate-950">
                    {['Lead', 'Contact', 'Source', 'Stage'].map((h) => (
                      <th key={h} role="columnheader" className="px-5 py-3 @max-[860px]:px-3 text-[11px] font-semibold uppercase tracking-[0.08em] text-muted">
                        {h}
                      </th>
                    ))}
                    <th role="columnheader" className="px-5 py-3 @max-[860px]:px-3 text-right text-[11px] font-semibold uppercase tracking-[0.08em] text-muted">
                      Actions
                    </th>
                  </tr>
                </thead>
                <tbody role="rowgroup" className={cn('divide-y divide-line-soft dark:divide-slate-800', cardTable.tbody, narrowCards.tbody)}>
                  {!pageQuery.data ? (
                    <tr role="row" className={cn(cardTable.messageRow, narrowCards.messageRow)}>
                      <td role="cell" colSpan={5} className={cn(cardTable.messageCell, narrowCards.messageCell)}>
                        <LoadError
                          what="leads"
                          retrying={pageQuery.isFetching}
                          onRetry={() => {
                            pageQuery.refetch();
                            if (allLeads.isError) allLeads.refetch();
                          }}
                        />
                      </td>
                    </tr>
                  ) : pageLeads.length === 0 ? (
                    <tr role="row" className={cn(cardTable.messageRow, narrowCards.messageRow)}>
                      <td role="cell" colSpan={5} className={cn('px-5 py-12 text-center text-sm text-muted', cardTable.messageCell, narrowCards.messageCell)}>
                        No leads found matching your search or filters.
                      </td>
                    </tr>
                  ) : (
                    pageLeads.map((lead) => (
                      <tr key={lead.id} role="row" className={cn(cardTable.row, narrowCards.row)}>
                        <td role="cell" className={cn('px-5 py-3.5 @max-[860px]:px-3', cardTable.cell, narrowCards.cell)}>
                          <div className={cn('flex items-center gap-3', cardTable.value, narrowCards.value)}>
                            <Avatar name={lead.name} size={36} />
                            <div>
                              {leadName(lead, 'text-sm max-md:-my-1.5 max-md:min-h-10')}
                              <div className="mt-0.5 flex items-center gap-1 text-xs text-muted">
                                <CalendarClock className="h-3 w-3" />
                                <span>{formatCreated(lead.created_at)}</span>
                              </div>
                            </div>
                          </div>
                        </td>
                        <td role="cell" data-label="Contact" className={cn('px-5 py-3.5 @max-[860px]:px-3', cardTable.cell, cardTable.cellLabel, narrowCards.cell, narrowCards.cellLabel)}>
                          <div className={cn('space-y-1 text-sm text-ink-2', cardTable.value, narrowCards.value)}>
                            <div className="flex items-center gap-2">
                              <Phone className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                              <span className="whitespace-nowrap tabular-nums">{displayPhone(lead.phone)}</span>
                            </div>
                            {lead.email && (
                              <div className="flex items-center gap-2">
                                <Mail className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                                <span className="[overflow-wrap:anywhere]">{lead.email}</span>
                              </div>
                            )}
                          </div>
                        </td>
                        <td role="cell" data-label="Source" className={cn('px-5 py-3.5 @max-[860px]:px-3', cardTable.cell, cardTable.cellLabel, narrowCards.cell, narrowCards.cellLabel)}>
                          <div className={cn(cardTable.value, narrowCards.value)}>
                            <Badge tone="neutral" className="capitalize">
                              {sourceLabel(lead.source) || 'Unknown'}
                            </Badge>
                          </div>
                        </td>
                        <td role="cell" data-label="Stage" className={cn('px-5 py-3.5 @max-[860px]:px-3', cardTable.cell, cardTable.cellLabel, narrowCards.cell, narrowCards.cellLabel)}>
                          <div className={cn(cardTable.value, narrowCards.value)}>
                            {stageSelect(lead)}
                            {lostReasonNote(lead)}
                          </div>
                        </td>
                        <td role="cell" className={cn('px-5 py-3.5 @max-[860px]:px-3 text-right', cardTable.cell, narrowCards.cell)}>
                          <div className={cn(cardTable.value, narrowCards.value, 'max-md:text-left @max-[780px]:text-left')}>
                          {isLost(lead) ? (
                            <span className="text-xs text-muted">Lost</span>
                          ) : !isConverted(lead) ? (
                            canConvertLead ? (
                              convertButton(lead)
                            ) : (
                              <span className="text-xs italic text-slate-400">No convert permission</span>
                            )
                          ) : (
                            <Badge tone="ok">Converted</Badge>
                          )}
                          </div>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
            {pageQuery.data && (
              <PaginationBar
                page={listState.page}
                pageSize={listState.size}
                total={pageQuery.data.total}
                onPageChange={(page) => list.update({ page })}
                onPageSizeChange={(size) => list.update({ size })}
              />
            )}
          </Card>
        ) : (
          /* Kanban View */
          <div className="flex w-full snap-x items-start gap-4 overflow-x-auto pb-4">
            {STAGES.map((stage) => {
              const stageLeads = filteredLeads.filter((l) => l.stage === stage.key);
              return (
                <div
                  key={stage.key}
                  className="flex min-h-[500px] w-[calc(100%-1.5rem)] max-w-[300px] flex-shrink-0 snap-start flex-col space-y-3 rounded-2xl border border-line bg-canvas p-3 sm:w-[300px] dark:border-slate-800 dark:bg-slate-900/50"
                >
                  <div className="flex items-center justify-between px-1 pb-1">
                    <div className="flex items-center gap-2.5">
                      <span className={cn('h-2.5 w-2.5 rounded-full', stage.dot)} aria-hidden="true" />
                      <span className="font-display text-sm font-bold text-ink">{stage.label}</span>
                    </div>
                    <span className="rounded-full border border-line bg-card px-2.5 py-0.5 text-xs font-bold tabular-nums text-ink-2">
                      {stageLeads.length}
                    </span>
                  </div>

                  <div className="flex-1 space-y-3">
                    {stageLeads.length === 0 ? (
                      <div className="flex h-full min-h-[100px] items-center justify-center rounded-xl border-2 border-dashed border-line p-4">
                        <span className="text-center text-xs font-medium text-slate-400">No leads in this stage</span>
                      </div>
                    ) : (
                      stageLeads.map((lead) => (
                        <Card key={lead.id} className="space-y-3 p-4">
                          <div className="flex items-start gap-3">
                            <Avatar name={lead.name} size={32} />
                            <div className="min-w-0">
                              {leadName(lead, 'text-sm leading-tight max-md:-my-1.5 max-md:min-h-10')}
                              <p className="mt-1 text-[10.5px] font-semibold uppercase tracking-wider text-slate-400">
                                {sourceLabel(lead.source) || 'Unknown Source'}
                              </p>
                            </div>
                          </div>

                          <div className="space-y-1.5 rounded-lg bg-canvas p-2.5 text-xs text-ink-2">
                            <div className="flex items-center gap-2">
                              <Phone className="h-3.5 w-3.5 text-slate-400" />
                              <span className="font-medium tabular-nums">{displayPhone(lead.phone)}</span>
                            </div>
                            {lead.email && (
                              <div className="flex items-center gap-2">
                                <Mail className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                                <span className="min-w-0 [overflow-wrap:anywhere]">{lead.email}</span>
                              </div>
                            )}
                          </div>

                          <div className="flex items-center justify-between gap-2 pt-0.5">
                            {stageSelect(lead, true)}
                            {!isConverted(lead) && !isLost(lead) && canConvertLead && convertButton(lead, true)}
                          </div>
                          {lostReasonNote(lead)}
                        </Card>
                      ))
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {/* Add Lead Drawer */}
        <AddLeadSlideOver isOpen={isAddOpen} onClose={() => setIsAddOpen(false)} />
        <LostReasonSlideOver
          lead={lostLead}
          saving={updateStage.isPending}
          onClose={() => setLostLead(null)}
          onSave={handleLostSave}
        />
        {convertTarget && (
          <ConvertLeadSlideOver
            key={convertTarget.id}
            lead={convertTarget}
            saving={convertLead.isPending}
            onClose={() => setConvertTarget(null)}
            onConfirm={(body) => handleConvert(convertTarget, body)}
          />
        )}
        {openLead && !editLead && (
          <LeadDetailSlideOver
            row={openLead}
            assigneeName={assignees.find((t) => t.id === openLead.assigned_to)?.name}
            canEdit={canEditLead}
            canConvert={canConvertLead}
            canOpenPatient={canAccessModule('patients')}
            onClose={() => setOpenLead(null)}
            onEdit={setEditLead}
            onConvert={(lead) => {
              setOpenLead(null);
              setConvertTarget(lead);
            }}
          />
        )}
        {editLead && (
          <AddLeadSlideOver
            isOpen
            lead={editLead}
            onClose={() => setEditLead(null)}
            onShowNewVersion={() => {
              setEditLead(null);
              void queryClient.invalidateQueries({ queryKey: LEADS_QUERY_KEY });
            }}
          />
        )}
      </div>
    </AppShell>
  );
}
