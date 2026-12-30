'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Suspense, useEffect, useRef, useState } from 'react';
import { toast } from 'sonner';
import { ChevronLeft, ChevronRight, Loader2, Plus, Search, Users } from 'lucide-react';
import { api } from '@/lib/api';
import { AGE_OR_DOB_HELP, MAX_PATIENT_AGE, ageDobBody, ageDobErrors, ageFieldFor, clinicToday, hasAgeDobError } from '@/lib/age-dob';
import { fullName } from '@/lib/format';
import { useSubmitOnce } from '@/lib/use-submit-once';
import type { Patient } from '@/lib/types';
import { Avatar, Button, FieldLabel, inputClass, PageHeader } from '@/components/ui/brand';
import { SlideOver } from '@/components/ui/SlideOver';
import { useCan } from '@/components/staff/session-context';
import { EmptyState, NoAccess } from '@/components/screening/indicators';
import { displayPhone } from '@/lib/phone';
import { apiParams, orderForSort, useListState, type ListStateConfig } from '@/lib/list-state';
import { ListToolbar, SortControl } from '@/components/ui/ListControls';

const PAGE_SIZE = 25;
// Patient number is the order the list has always had. Sort, search and page live in the URL.
const PATIENT_LIST: ListStateConfig = {
  sorts: ['display_number', 'name', 'created', 'modified'],
  defaultSort: 'display_number',
  defaultOrder: 'asc',
  orderFor: { display_number: 'asc', name: 'asc', created: 'desc', modified: 'desc' },
  pageSizes: [PAGE_SIZE],
  defaultSize: PAGE_SIZE,
};
const SORT_OPTIONS = [
  { value: 'display_number', label: 'Patient number' },
  { value: 'name', label: 'Name' },
  { value: 'created', label: 'Date added' },
  { value: 'modified', label: 'Last updated' },
] as const;

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

function AddPatient({ open, onClose }: { open: boolean; onClose: () => void }) {
  const router = useRouter();
  const [form, setForm] = useState({ first_name: '', last_name: '', phone: '', age: '', dob: '' });
  const [tried, setTried] = useState(false);
  const checks = ageDobErrors(form.age, form.dob);
  const ageMessage = tried ? (checks.missing ?? checks.mismatch) : undefined;
  const [error, setError] = useState<string | null>(null);
  const create = useMutation({
    mutationFn: () =>
      api.post<Patient>('/patients', {
        first_name: form.first_name.trim(),
        last_name: form.last_name.trim(),
        phone: form.phone.trim() || null,
        ...ageDobBody(form.age, form.dob),
      }),
    onSuccess: (p) => {
      toast.success('Patient added');
      onClose();
      router.push(`/patients/${p.id}`);
    },
    onError: (e: Error) => setError(e.message),
  });
  const createOnce = useSubmitOnce<void>(create.mutate);
  return (
    <SlideOver isOpen={open} onClose={onClose} title="Add patient" subtitle="Name and age or date of birth are needed to send a screener.">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          setError(null);
          setTried(true);
          if (!form.first_name.trim() || !form.last_name.trim()) {
            setError('First and last name are required.');
            return;
          }
          if (hasAgeDobError(checks)) return;
          createOnce();
        }}
      >
        {error ? (
          <p role="alert" className="rounded-[10px] bg-danger-wash px-3 py-2 text-sm text-danger">
            {error}
          </p>
        ) : null}
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <FieldLabel htmlFor="p-first">First name</FieldLabel>
            <input id="p-first" className={inputClass} value={form.first_name} onChange={(e) => setForm({ ...form, first_name: e.target.value })} autoComplete="off" />
          </div>
          <div>
            <FieldLabel htmlFor="p-last">Last name</FieldLabel>
            <input id="p-last" className={inputClass} value={form.last_name} onChange={(e) => setForm({ ...form, last_name: e.target.value })} autoComplete="off" />
          </div>
        </div>
        <fieldset aria-describedby="p-age-help">
          <legend className="sr-only">Age or date of birth (one is needed)</legend>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <FieldLabel htmlFor="p-age">Age (years)</FieldLabel>
              <input
                id="p-age"
                className={inputClass}
                inputMode="numeric"
                maxLength={3}
                placeholder={`0 to ${MAX_PATIENT_AGE}`}
                value={form.age}
                aria-invalid={!!(checks.age || ageMessage)}
                onChange={(e) => setForm({ ...form, age: e.target.value.replace(/\D/g, '').slice(0, 3) })}
              />
              {checks.age ? (
                <p role="alert" className="mt-1.5 text-xs font-medium text-danger">
                  {checks.age}
                </p>
              ) : null}
            </div>
            <div>
              <FieldLabel htmlFor="p-dob">Date of birth</FieldLabel>
              <input
                id="p-dob"
                className={inputClass}
                type="date"
                max={clinicToday()}
                value={form.dob}
                aria-invalid={!!(checks.dob || ageMessage)}
                onChange={(e) => {
                  // The date of birth fills in the age; clearing it leaves the age alone.
                  const filled = ageFieldFor(e.target.value);
                  setForm({ ...form, dob: e.target.value, ...(filled !== null ? { age: filled } : {}) });
                }}
              />
              {checks.dob ? (
                <p role="alert" className="mt-1.5 text-xs font-medium text-danger">
                  {checks.dob}
                </p>
              ) : null}
            </div>
          </div>
          <p id="p-age-help" role={ageMessage ? 'alert' : undefined} className={ageMessage ? 'mt-1.5 text-xs font-medium text-danger' : 'mt-1.5 text-xs text-muted'}>
            {ageMessage ?? AGE_OR_DOB_HELP}
          </p>
        </fieldset>
        <div>
          <FieldLabel htmlFor="p-phone">Mobile number</FieldLabel>
          <input id="p-phone" className={inputClass} inputMode="tel" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} placeholder="98765 43210" />
          <p className="mt-1.5 text-xs text-muted">Used for the WhatsApp link. Optional.</p>
        </div>
        <Button type="submit" disabled={create.isPending} className="w-full sm:w-auto">
          {create.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
          Add patient
        </Button>
      </form>
    </SlideOver>
  );
}

export default function PatientsPage() {
  // useSearchParams (sort, search and page live in the URL) needs a Suspense boundary.
  return (
    <Suspense fallback={null}>
      <PatientsList />
    </Suspense>
  );
}

function PatientsList() {
  const canView = useCan('patients.view');
  const canCreate = useCan('patients.create');
  const list = useListState(PATIENT_LIST);
  const { state } = list;
  const q = state.q.trim();
  const [search, setSearch] = useState(state.q);
  const [adding, setAdding] = useState(false);

  // The box follows what is typed; the URL (and the list) follow it after a short pause.
  // A change that comes from elsewhere (Clear) is copied back into the box.
  const typed = useDebounced(search.trim(), 250);
  const pushed = useRef(state.q);
  useEffect(() => {
    if (typed === pushed.current) return;
    pushed.current = typed;
    list.update({ q: typed });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [typed]);
  useEffect(() => {
    if (state.q === pushed.current) return;
    pushed.current = state.q;
    setSearch(state.q);
  }, [state.q]);
  // A patient is being opened: drop a search still waiting for its pause, because its URL
  // update would cancel the navigation. Not called for Ctrl / Cmd click (new tab).
  const dropPendingSearch = () => {
    pushed.current = search.trim();
  };

  const query = useQuery({
    queryKey: ['patients', q, state.sort, state.order, state.page],
    enabled: canView,
    queryFn: () => {
      const params = new URLSearchParams({ page: String(state.page), page_size: String(PAGE_SIZE) });
      for (const [k, v] of Object.entries(apiParams(state, PATIENT_LIST))) if (v) params.set(k, String(v));
      return api.getPage<Patient[]>(`/patients?${params}`);
    },
  });

  const rows = query.data?.data ?? [];
  const total = query.data?.meta?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  // A page past the end (patients removed meanwhile) goes back to the last one.
  useEffect(() => {
    if (query.data && total > 0 && state.page > pages) list.update({ page: pages });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query.data, total, state.page, pages]);

  if (!canView) return <NoAccess what="patients" />;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Patients"
        subtitle="Open a patient to send a screener or review their results."
        actions={
          canCreate ? (
            <Button onClick={() => setAdding(true)}>
              <Plus className="h-4 w-4" />
              Add patient
            </Button>
          ) : null
        }
      />

      <div className="relative max-w-md">
        <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" aria-hidden="true" />
        <label htmlFor="patient-search" className="sr-only">
          Search patients
        </label>
        <input
          id="patient-search"
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search by name or phone"
          className={`${inputClass} h-11 pl-10`}
        />
      </div>

      <ListToolbar active={list.active} onClear={list.clear}>
        <SortControl
          options={SORT_OPTIONS}
          sort={state.sort}
          order={state.order}
          onChange={(sort, order) =>
            list.update({ sort, order: sort === state.sort ? order : orderForSort(PATIENT_LIST, sort) })
          }
        />
      </ListToolbar>

      {query.isPending ? (
        <div className="flex justify-center py-16">
          <Loader2 className="h-6 w-6 animate-spin text-grove" aria-label="Loading" />
        </div>
      ) : query.isError ? (
        <EmptyState icon={Users} title="Could not load patients" action={<Button onClick={() => query.refetch()}>Try again</Button>}>
          {query.error.message}
        </EmptyState>
      ) : rows.length === 0 ? (
        <EmptyState icon={Users} title={q ? 'No patients match' : 'No patients yet'}>
          {q ? 'Try another name or number.' : canCreate ? 'Add your first patient to send a screener.' : 'Patients added in the clinic will appear here.'}
        </EmptyState>
      ) : (
        <div className="space-y-3">
        <ul className="divide-y divide-line-soft overflow-hidden rounded-2xl border border-line bg-card shadow-card">
          {rows.map((p) => (
            <li key={p.id}>
              <Link href={`/patients/${p.id}`} onNavigate={dropPendingSearch} className="flex items-center gap-3 px-4 py-3.5 transition-colors hover:bg-canvas/70 sm:px-5">
                <Avatar name={fullName(p)} size={38} />
                <span className="min-w-0 flex-1">
                  <span className="block font-semibold text-ink [overflow-wrap:anywhere]">{fullName(p)}</span>
                  <span className="block truncate text-xs text-muted">
                    {[displayPhone(p.phone), p.age ? `${p.age} yrs` : null].filter(Boolean).join(' · ') || 'No phone on file'}
                  </span>
                </span>
                <ChevronRight className="h-4 w-4 text-slate-400" aria-hidden="true" />
              </Link>
            </li>
          ))}
        </ul>
        <nav aria-label="Patient pages" className="flex flex-wrap items-center justify-between gap-3 text-xs text-muted">
          <span className="tabular-nums">
            Showing {(state.page - 1) * PAGE_SIZE + 1}-{Math.min(total, state.page * PAGE_SIZE)} of {total}
          </span>
          <div className="flex items-center gap-3">
            <span className="tabular-nums">
              Page {state.page} of {pages}
            </span>
            <Button variant="secondary" className="h-9 px-3" disabled={state.page <= 1} onClick={() => list.update({ page: state.page - 1 })} aria-label="Previous page">
              <ChevronLeft className="h-4 w-4" />
            </Button>
            <Button variant="secondary" className="h-9 px-3" disabled={state.page >= pages} onClick={() => list.update({ page: state.page + 1 })} aria-label="Next page">
              <ChevronRight className="h-4 w-4" />
            </Button>
          </div>
        </nav>
        </div>
      )}

      <AddPatient open={adding} onClose={() => setAdding(false)} />
    </div>
  );
}
