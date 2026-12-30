'use client';

import React from 'react';
import { ShieldCheck, Users } from 'lucide-react';
import { DataTable, Column } from '../../../components/ui/DataTable';
import { ListToolbar, SortControl } from '../../../components/ui/ListControls';
import { SegmentGroup, SegmentTab } from '../../../components/ui/brand';
import { orderForSort, useListState, type ListStateConfig } from '../../../lib/list-state';
import { AuditLog } from '../../../types/api';
import { LoadError } from '../../settings/components/LoadError';
import { useAuditLogs } from '../api';
import { AuditRow } from './AuditRow';

const AUDIT_LIST: ListStateConfig = {
  prefix: 'audit',
  sorts: ['created', 'action', 'entity'],
  defaultSort: 'created',
  defaultOrder: 'desc',
  orderFor: { created: 'desc', action: 'asc', entity: 'asc' },
  filters: { mine: ['1'], all: ['1'] },
  pageSizes: [50],
  defaultSize: 50,
};
const SORT_OPTIONS = [
  { value: 'created', label: 'Time' },
  { value: 'action', label: 'Action' },
  { value: 'entity', label: 'Record type' },
];

const COLUMNS: Column<AuditLog>[] = [{ key: 'activity', header: 'Activity', render: (log) => <AuditRow log={log} /> }];

/** Settings > Audit Log. Opens on the key actions; the switch shows everything. */
export function AuditLogPanel({ userId }: { userId: string | null }) {
  const list = useListState(AUDIT_LIST);
  const onlyMine = list.state.filters.mine === '1';
  const showAll = list.state.filters.all === '1';

  const { data, isLoading, isError, isFetching, refetch } = useAuditLogs(
    list.state.page,
    50,
    onlyMine ? userId : null,
    true,
    { sort: list.state.sort, order: list.state.order },
    showAll ? 'all' : 'key',
  );
  const logs = data?.data || [];
  const total = data?.meta?.total ?? logs.length;

  return (
    <div className="max-w-4xl space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SegmentGroup aria-label="Audit log scope">
          <SegmentTab active={!onlyMine} onClick={() => list.update({ filters: { mine: '' } })} icon={Users}>
            All users
          </SegmentTab>
          <SegmentTab active={onlyMine} onClick={() => list.update({ filters: { mine: '1' } })} icon={ShieldCheck}>
            Only my actions
          </SegmentTab>
        </SegmentGroup>
        <label className="inline-flex cursor-pointer items-center gap-2 text-[13px] font-semibold text-ink-2">
          <input
            type="checkbox"
            role="switch"
            checked={showAll}
            onChange={(e) => list.update({ filters: { all: e.target.checked ? '1' : '' } })}
            className="h-4 w-4 cursor-pointer accent-[var(--brand-navy)]"
          />
          Show all activity
        </label>
      </div>
      <p className="text-xs text-muted">
        {showAll
          ? 'Everything recorded in this clinic. Times are in IST.'
          : 'Key actions: passwords, discounts, deletes, voids, downloads, exports, shared reports, and changes to users and access. Times are in IST.'}
      </p>
      <ListToolbar active={list.active} onClear={list.clear}>
        <SortControl
          options={SORT_OPTIONS}
          sort={list.state.sort}
          order={list.state.order}
          onChange={(sort, order) =>
            list.update({ sort, order: sort === list.state.sort ? order : orderForSort(AUDIT_LIST, sort) })
          }
        />
      </ListToolbar>
      {isError && !data ? (
        <LoadError what="the audit log" onRetry={() => void refetch()} busy={isFetching} />
      ) : (
        <DataTable
          columns={COLUMNS}
          data={logs}
          isLoading={isLoading}
          totalItems={total}
          currentPage={list.state.page}
          pageSize={50}
          onPageChange={(page) => list.update({ page })}
          emptyMessage={showAll ? 'No audit entries yet.' : 'No key actions yet.'}
        />
      )}
    </div>
  );
}
