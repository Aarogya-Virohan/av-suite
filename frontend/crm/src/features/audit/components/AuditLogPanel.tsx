'use client';

import React from 'react';
import { DataTable, Column } from '../../../components/ui/DataTable';
import { DateRangeFilter, FilterSelect, ListToolbar } from '../../../components/ui/ListControls';
import { hasCapability } from '../../../config/permissions';
import { useListState } from '../../../lib/list-state';
import { useAuthStore } from '../../../store';
import { AuditLog } from '../../../types/api';
import { PatientSearchField } from '../../patients/components/PatientSearchField';
import { LoadError } from '../../settings/components/LoadError';
import { useAuditLogs, useAuditPeople, type AuditPerson } from '../api';
import { WHEN_OPTIONS, auditListConfig, auditQuery, whatOptions } from '../filters';
import { AuditRow } from './AuditRow';

const PAGE_SIZE = 50;
const COLUMNS: Column<AuditLog>[] = [{ key: 'activity', header: 'Activity', render: (log) => <AuditRow log={log} /> }];

/** "Me", then the others by name. Somebody the list does not hold (yet) keeps a place, so the box never says "Everyone" for them. */
function whoOptions(people: AuditPerson[], userId: string | null, chosen: string | undefined) {
  const others = people.filter((p) => p.id !== userId);
  const options = others.map((p) => ({ value: p.id, label: p.is_member ? p.name : `${p.name} (left)` }));
  if (chosen && chosen !== userId && !others.some((p) => p.id === chosen)) {
    options.push({ value: chosen, label: 'Chosen person' });
  }
  return userId ? [{ value: userId, label: 'Me' }, ...options] : options;
}

/** Settings > Audit Log: who did this, and when? One list, newest first, four filters (D-051). */
export function AuditLogPanel({ userId }: { userId: string | null }) {
  // Not one of the CRM's own permission keys, so it is read as the server sent it.
  const screening = useAuthStore((s) => s.capabilities?.['screening.view']);
  const canSeeScreening = screening === 'all' || screening === 'own';
  const canSeePatients = hasCapability('patients.view');

  const list = useListState(auditListConfig(canSeeScreening, canSeePatients));
  const filters = list.state.filters;
  const query = auditQuery(filters);
  const { page } = list.state;

  const { data, isLoading, isError, isFetching, refetch } = useAuditLogs(page, PAGE_SIZE, query);
  const people = useAuditPeople();
  const logs = data?.data ?? [];

  // The patient's name comes with the rows. Kept, so it stays while another filter loads.
  const names = React.useRef<Record<string, string | null>>({});
  const patient = query.patient_id ?? '';
  if (patient && data?.meta?.patient !== undefined) names.current[patient] = data.meta.patient;
  const patientName =
    names.current[patient] === null ? 'Patient not found' : names.current[patient] ?? 'Chosen patient';

  const active = [query.user_id, filters.when, filters.what, patient].filter(Boolean).length;

  return (
    <div className="max-w-4xl space-y-4">
      <ListToolbar active={active} onClear={list.clear}>
        <FilterSelect
          label="Who"
          allLabel="Everyone"
          value={query.user_id ?? ''}
          options={whoOptions(people.data ?? [], userId, query.user_id)}
          onChange={(who) => list.update({ filters: { who } })}
        />
        <FilterSelect
          label="When"
          allLabel="All time"
          value={filters.when ?? ''}
          options={WHEN_OPTIONS}
          onChange={(when) => list.update({ filters: { when, from: '', to: '' } })}
        />
        {filters.when === 'dates' && (
          <DateRangeFilter
            label="Date"
            from={filters.from ?? ''}
            to={filters.to ?? ''}
            onChange={(range) => list.update({ filters: range })}
          />
        )}
        <FilterSelect
          label="What"
          wide
          allLabel="Everything"
          value={filters.what ?? ''}
          options={whatOptions(canSeeScreening)}
          onChange={(what) => list.update({ filters: { what } })}
        />
        {canSeePatients && (
          <div className="col-span-2 min-w-0 sm:w-64">
            <PatientSearchField
              id="audit-patient"
              label="Patient"
              filter
              emptyLabel="All patients"
              value={patient}
              chosenLabel={patientName}
              onChange={(id) => list.update({ filters: { patient: id } })}
              onClear={() => list.update({ filters: { patient: '' } })}
            />
          </div>
        )}
      </ListToolbar>
      <p className="text-xs text-muted">
        Times are in India time. To see who only opened a record, choose Opened records.
      </p>
      {isError && !data ? (
        <LoadError what="the audit log" onRetry={() => void refetch()} busy={isFetching} />
      ) : (
        <DataTable
          columns={COLUMNS}
          data={logs}
          isLoading={isLoading}
          totalItems={data?.meta?.total ?? logs.length}
          currentPage={page}
          pageSize={PAGE_SIZE}
          onPageChange={(next) => list.update({ page: next })}
          emptyMessage={active > 0 ? 'Nothing found for these filters.' : 'No audit entries yet.'}
        />
      )}
    </div>
  );
}
