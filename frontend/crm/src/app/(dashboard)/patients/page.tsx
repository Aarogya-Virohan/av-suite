'use client';

import React, { useState } from 'react';
import { useRouter } from 'next/navigation';
import { AppShell } from '../../../components/layout/AppShell';
import { DataTable, Column } from '../../../components/ui/DataTable';
import { usePatientCaseId, usePatients } from '../../../features/patients/api';
import { useAssignableTherapists } from '../../../features/appointments/api';
import { orderForSort, useListState, type ListStateConfig } from '../../../lib/list-state';
import { DateRangeFilter, FilterSelect, ListToolbar, SortControl } from '../../../components/ui/ListControls';
import { AddPatientSlideOver } from '../../../features/patients/components/AddPatientSlideOver';
import { LoadError } from '../../../features/patients/components/LoadError';
import { WhatsAppButton } from '../../../components/ui/WhatsAppButton';
import { Patient, PatientStatus } from '../../../types/api';
import { Plus, Phone } from 'lucide-react';
import { canAccessModule, canPerformAction, usePermissionSubscription } from '../../../config/permissions';
import { AccessRestricted } from '../../../components/ui/AccessRestricted';
import { Avatar, Badge, type BadgeTone, Button, PageHeader, inputClass } from '../../../components/ui/brand';
import { displayPhone } from '../../../lib/phone';
import { formatPersonName } from '../../../lib/person-name';

const STATUS_TONE: Record<PatientStatus, BadgeTone> = {
  active: 'ok',
  inactive: 'neutral',
  discharged: 'info',
};

/*
 * Restyled to the AV Suite theme. Also fixed:
 * - Each row printed the full patient UUID under the name.
 * - The status filter used to filter only the loaded page (L-33). The API
 *   now filters by status, so the filter covers the whole list and the
 *   pagination counts match it.
 */
const PATIENT_LIST: ListStateConfig = {
  sorts: ['display_number', 'name', 'created', 'modified', 'status', 'age'],
  // Newest first on this page only; other tools keep the order of the API.
  defaultSort: 'created',
  defaultOrder: 'desc',
  orderFor: { display_number: 'asc', name: 'asc', created: 'desc', modified: 'desc', status: 'asc', age: 'asc' },
  filters: { status: ['active', 'inactive', 'discharged'], therapist: null, start_date: null, end_date: null },
  pageSizes: [10, 25, 50, 100],
  defaultSize: 10,
};
const PATIENT_SORT_OPTIONS = [
  { value: 'display_number', label: 'Patient ID' },
  { value: 'name', label: 'Name' },
  { value: 'created', label: 'Date registered' },
  { value: 'modified', label: 'Date modified' },
  { value: 'status', label: 'Status' },
  { value: 'age', label: 'Age' },
];
const PATIENT_STATUS_OPTIONS = [
  { value: 'active', label: 'Active' },
  { value: 'inactive', label: 'Inactive' },
  { value: 'discharged', label: 'Discharged' },
];

// useSearchParams (sort, filters and page live in the URL) needs a Suspense boundary.
export default function PatientsPage() {
  return (
    <React.Suspense fallback={null}>
      <PatientsPageContent />
    </React.Suspense>
  );
}

function PatientsPageContent() {
  usePermissionSubscription(); // see Decisions.md D-013
  const router = useRouter();
  const list = useListState(PATIENT_LIST);
  const { state } = list;
  const isAllowed = canAccessModule('patients');
  const statusFilter = state.filters.status as PatientStatus | undefined;
  const { data: response, isLoading, error, refetch } = usePatients(state.q, state.page, state.size, isAllowed, statusFilter, {
    sort: state.sort,
    order: state.order,
    therapist: state.filters.therapist,
    start_date: state.filters.start_date,
    end_date: state.filters.end_date,
  });
  const { data: therapists = [] } = useAssignableTherapists(isAllowed);
  const patients = response?.data || [];
  const meta = response?.meta;
  const [isAddOpen, setIsAddOpen] = useState(false);
  const caseId = usePatientCaseId();

  if (!isAllowed) {
    // AccessRestricted renders its own AppShell.
    return <AccessRestricted />;
  }

  const columns: Column<Patient>[] = [
    {
      key: 'display_number',
      header: 'Patient ID',
      sortKey: 'display_number',
      render: (patient) => (
        <span className="whitespace-nowrap font-mono text-xs font-semibold text-ink-2">{caseId(patient.display_number)}</span>
      ),
    },
    {
      key: 'name',
      header: 'Patient Name',
      sortKey: 'name',
      render: (patient) => (
        <div className="flex items-center gap-3">
          <Avatar name={formatPersonName(null, patient.first_name, patient.last_name)} size={34} />
          <p className="min-w-0 truncate whitespace-nowrap font-semibold text-ink">
            {formatPersonName(null, patient.first_name, patient.last_name)}
          </p>
        </div>
      ),
    },
    {
      key: 'phone',
      header: 'Phone Number',
      render: (patient) => (
        <div className="flex items-center gap-2">
          <span className="flex items-center gap-1.5 whitespace-nowrap text-xs text-ink-2 tabular-nums">
            <Phone className="h-3.5 w-3.5 text-slate-400" />
            {displayPhone(patient.phone)}
          </span>
          <WhatsAppButton phone={patient.phone} name={formatPersonName(null, patient.first_name, patient.last_name)} patientId={caseId(patient.display_number)} />
        </div>
      ),
    },
    {
      key: 'chief_complaint',
      header: 'Chief Complaint',
      render: (patient) => <span className="line-clamp-1 text-xs text-ink-2 max-md:line-clamp-none">{patient.chief_complaint}</span>,
    },
    {
      key: 'status',
      header: 'Status',
      sortKey: 'status',
      render: (patient) => (
        <Badge tone={STATUS_TONE[patient.status] ?? 'neutral'} className="capitalize">
          {patient.status}
        </Badge>
      ),
    },
  ];

  return (
    <AppShell>
      <div className="space-y-6">
        <PageHeader
          title="Patients Directory"
          subtitle="Manage patient records and clinical notes"
          actions={
            <>
              {canPerformAction('createPatient') && (
                <Button onClick={() => setIsAddOpen(true)}>
                  <Plus className="h-4 w-4" />
                  <span>Add Patient</span>
                </Button>
              )}
            </>
          }
        />

        <ListToolbar active={list.active} onClear={list.clear}>
          <SortControl
            options={PATIENT_SORT_OPTIONS}
            sort={state.sort}
            order={state.order}
            onChange={(sort, order) => list.update({ sort, order: sort === state.sort ? order : orderForSort(PATIENT_LIST, sort) })}
          />
          <FilterSelect
            label="Status"
            value={state.filters.status ?? ''}
            options={PATIENT_STATUS_OPTIONS}
            allLabel="All statuses"
            onChange={(v) => list.update({ filters: { status: v } })}
          />
          {/* Only people who may book see the names; without names there is nothing to choose. */}
          {therapists.length > 0 && (
            <FilterSelect
              label="Therapist"
              value={state.filters.therapist ?? ''}
              options={therapists.map((t) => ({ value: t.id, label: t.name }))}
              allLabel="All therapists"
              onChange={(v) => list.update({ filters: { therapist: v } })}
            />
          )}
          <DateRangeFilter
            label="Registered"
            from={state.filters.start_date ?? ''}
            to={state.filters.end_date ?? ''}
            onChange={(r) => list.update({ filters: { start_date: r.from, end_date: r.to } })}
          />
        </ListToolbar>

        {error && !response ? (
          <LoadError what="patients" error={error} onRetry={() => refetch()} />
        ) : (
        <DataTable
          columns={columns}
          data={patients}
          isLoading={isLoading}
          searchValue={state.q}
          onSearchChange={(q) => list.update({ q })}
          sort={{ key: state.sort, order: state.order }}
          onSortChange={(key) =>
            list.update(
              key === state.sort ? { order: state.order === 'asc' ? 'desc' : 'asc' } : { sort: key, order: orderForSort(PATIENT_LIST, key) },
            )
          }
          searchPlaceholder="Name, phone or Patient ID"
          emptyMessage={statusFilter ? `No ${statusFilter} patients found.` : 'No patients found.'}
          onRowClick={(patient) => router.push(`/patients/${patient.id}`)}
          totalItems={meta?.total}
          currentPage={state.page}
          pageSize={state.size}
          onPageChange={(page) => list.update({ page })}
          onPageSizeChange={(size) => list.update({ size })}
        />
        )}

        <AddPatientSlideOver isOpen={isAddOpen} onClose={() => setIsAddOpen(false)} />
      </div>
    </AppShell>
  );
}
