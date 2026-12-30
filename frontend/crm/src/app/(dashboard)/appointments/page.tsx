'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import { AppShell } from '../../../components/layout/AppShell';
import {
  FORM_REQUESTS_PAGE_SIZE,
  FORM_REQUESTS_QUERY_KEY,
  useAppointmentList,
  useAssignableTherapists,
  useFormRequests,
  useUpdateAppointmentStatus,
} from '../../../features/appointments/api';
import {
  appointmentDayLabel,
  appointmentListQuery,
  APPOINTMENTS_PAGE_SIZE,
  countLabel,
  pageInfo,
  type AppointmentListView,
  type AppointmentStatusFilter,
} from '../../../features/appointments/listing';
import { useClinicSettings } from '../../../features/settings/api';
import { AddAppointmentSlideOver } from '../../../features/appointments/components/AddAppointmentSlideOver';
import { RescheduleSlideOver } from '../../../features/appointments/components/RescheduleSlideOver';
import { RequestQueue } from '../../../features/appointments/components/RequestQueue';
import { RequestReviewSlideOver } from '../../../features/appointments/components/RequestReviewSlideOver';
import { BookingLinkCard } from '../../../features/appointments/components/BookingLinkCard';
import { STATUS_LABEL, type FormRequest } from '../../../features/appointments/requests';
import { AppointmentStatus, Appointment } from '../../../types/api';
import { Plus, Calendar as CalendarIcon, CalendarClock, ChevronLeft, History, ChevronRight, Clock, XCircle, QrCode } from 'lucide-react';
import { toast } from 'sonner';
import { useQueryClient } from '@tanstack/react-query';
import { useAuthStore } from '../../../store';
import { canAccessModule, canPerformAction, hasCapability, usePermissionSubscription } from '../../../config/permissions';
import { AccessRestricted } from '../../../components/ui/AccessRestricted';
import { Avatar, Button, Card, PageHeader, SegmentGroup, SegmentTab } from '../../../components/ui/brand';
import { cn } from '../../../lib/cn';
import { orderForSort, useListState, type ListStateConfig } from '../../../lib/list-state';
import { FilterSelect, ListToolbar, SortControl } from '../../../components/ui/ListControls';
import { PaginationBar } from '../../../components/ui/PaginationBar';
import { LoadProblem } from '../../../features/appointments/components/LoadProblem';
import { useRouter, useSearchParams } from 'next/navigation';
import { clinicTime, localToday } from '../../../lib/datetime';
import { BASE_PATH } from '../../../lib/hub';

const dayTitle = new Intl.DateTimeFormat('en-IN', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' });
const isDateParam = (v: string | null): v is string => !!v && /^\d{4}-\d{2}-\d{2}$/.test(v) && !Number.isNaN(new Date(`${v}T00:00:00`).getTime());

const STATUS_STYLE: Record<string, string> = {
  scheduled: 'bg-info-wash text-info border-info/20',
  completed: 'bg-ok-wash text-ok border-ok/20',
  cancelled: 'bg-danger-wash text-danger border-danger/20',
  no_show: 'bg-warn-wash text-warn border-warn/20',
};

const APPOINTMENT_SORT_OPTIONS = [
  { value: 'scheduled_at', label: 'Appointment time' },
  { value: 'created', label: 'Date created' },
  { value: 'modified', label: 'Date modified' },
  { value: 'patient', label: 'Patient name' },
  { value: 'therapist', label: 'Therapist' },
  { value: 'status', label: 'Status' },
];
const APPOINTMENT_STATUS_OPTIONS = [
  { value: 'scheduled', label: 'Scheduled' },
  { value: 'completed', label: 'Completed' },
  { value: 'cancelled', label: 'Cancelled' },
  { value: 'no_show', label: 'No show' },
];

const REQUEST_STATUS_OPTIONS = (['pending', 'approved', 'rejected'] as const).map((value) => ({ value, label: STATUS_LABEL[value] }));

/** The list's URL state. Time order follows the view (upcoming soonest first, past newest first). */
function appointmentListConfig(view: AppointmentListView): ListStateConfig {
  const timeOrder = view === 'past' ? 'desc' : 'asc';
  return {
    sorts: ['scheduled_at', 'created', 'modified', 'status', 'patient', 'therapist'],
    defaultSort: 'scheduled_at',
    defaultOrder: timeOrder,
    orderFor: { scheduled_at: timeOrder, created: 'desc', modified: 'desc', status: 'asc', patient: 'asc', therapist: 'asc' },
    filters: { status: ['scheduled', 'completed', 'cancelled', 'no_show'], therapist: null },
    pageSizes: [APPOINTMENTS_PAGE_SIZE],
    defaultSize: APPOINTMENTS_PAGE_SIZE,
  };
}

type SubTabKey = 'list' | 'requests' | 'bookingLink';

// useSearchParams needs a Suspense boundary for the production build.
export default function AppointmentsPage() {
  return (
    <React.Suspense fallback={null}>
      <AppointmentsPageContent />
    </React.Suspense>
  );
}

function AppointmentsPageContent() {
  usePermissionSubscription(); // see Decisions.md D-013
  const role = useAuthStore((s) => s.role);
  const isAllowed = canAccessModule('appointments');
  const canOpenPatient = canAccessModule('patients');
  // ?date=YYYY-MM-DD comes from the header calendar (C-01).
  const router = useRouter();
  const searchParams = useSearchParams();
  const dateParam = searchParams.get('date');
  const selectedDate = isDateParam(dateParam) ? dateParam : null;
  const updateStatus = useUpdateAppointmentStatus();

  const [activeSubTab, setActiveSubTab] = useState<SubTabKey>('list');
  const [isAddOpen, setIsAddOpen] = useState(false);
  const [rescheduleAppointment, setRescheduleAppointment] = useState<Appointment | null>(null);
  // Without a day the list shows Upcoming (from today) or Past (newest first),
  // a page at a time. The server filters by India day, status and therapist,
  // sorts by an allowlisted key and sends the total (D-028, L-24, L-39, N1).
  // Range, sort, filters and page are all in the URL.
  const range: Exclude<AppointmentListView, 'day'> = searchParams.get('range') === 'past' ? 'past' : 'upcoming';
  const view: AppointmentListView = selectedDate ? 'day' : range;
  const list = useListState(appointmentListConfig(view));
  const { state } = list;
  const page = state.page;
  const setRange = (next: Exclude<AppointmentListView, 'day'>) => {
    const params = new URLSearchParams(searchParams.toString());
    if (next === 'past') params.set('range', 'past');
    else params.delete('range');
    params.delete('page'); // a new range starts on page 1
    router.replace(params.size ? `/appointments?${params.toString()}` : '/appointments', { scroll: false });
  };
  const { data: therapists = [] } = useAssignableTherapists(isAllowed);
  const today = localToday();
  const listQuery = appointmentListQuery({
    view,
    today,
    day: selectedDate,
    status: (state.filters.status as AppointmentStatusFilter | undefined) ?? 'all',
    page,
    sort: state.sort,
    order: state.order,
    therapist: state.filters.therapist,
  });
  const { data: appointmentsResponse, isLoading, isError, isFetching, refetch } = useAppointmentList(listQuery, isAllowed);
  const appointments: Appointment[] = appointmentsResponse?.data || [];
  const total = appointmentsResponse?.meta.total ?? 0;
  const pager = pageInfo(page, APPOINTMENTS_PAGE_SIZE, total, appointments.length);
  const [reviewing, setReviewing] = useState<FormRequest | null>(null);
  const queryClient = useQueryClient();

  const canViewBookingRequests = hasCapability('booking.view');

  // The badge counts every waiting form. The queue shows one status and one
  // page of it; page 1 of New is the same request as the badge.
  const [requestStatus, setRequestStatus] = useState<FormRequest['status'] | ''>('pending');
  const [requestPage, setRequestPage] = useState(1);
  const waiting = useFormRequests('pending', 1, isAllowed && canViewBookingRequests);
  const queue = useFormRequests(requestStatus, requestPage, isAllowed && canViewBookingRequests && activeSubTab === 'requests');
  const requestPages = Math.max(1, Math.ceil((queue.data?.total ?? 0) / FORM_REQUESTS_PAGE_SIZE));
  React.useEffect(() => {
    // The last form of the last page was handled.
    if (queue.data && requestPage > requestPages) setRequestPage(requestPages);
  }, [queue.data, requestPage, requestPages]);

  // Booking link uses the clinic's unique slug from /auth/me (exact match on
  // the backend; the old fuzzy name match is gone, so D-016 is retired). If the
  // slug is not available the UUID is used; both resolve to this clinic only,
  // and links already shared with the UUID keep working.
  // The clinic from login is used first; settings are only read by roles that
  // may view them (staff got a 403 here, L-29).
  const authClinicSlug = useAuthStore((s) => s.clinic?.slug ?? null);
  const authClinicId = useAuthStore((s) => s.clinic?.id ?? null);
  const { data: clinicSettings } = useClinicSettings(hasCapability('settings.view'));
  const bookingKey = authClinicSlug || authClinicId || clinicSettings?.id || null;
  const [bookingUrl, setBookingUrl] = useState<string | null>(null);
  React.useEffect(() => {
    if (bookingKey && typeof window !== 'undefined') {
      setBookingUrl(`${window.location.origin}${BASE_PATH}/booking/${encodeURIComponent(bookingKey)}`);
    }
  }, [bookingKey]);
  const clinicName = useAuthStore((s) => s.clinic?.name) ?? clinicSettings?.name ?? '';

  if (!isAllowed) {
    return <AccessRestricted />;
  }

  const handleStatusChange = async (id: string, newStatus: AppointmentStatus) => {
    try {
      await updateStatus.mutateAsync({ id, status: newStatus });
      toast.success('Appointment status updated');
    } catch (err) {
      console.error(err);
      toast.error('Failed to update status');
    }
  };

  const pendingRequestsCount = waiting.data?.total ?? 0;

  return (
    <AppShell>
      <div className="space-y-5">
        <PageHeader
          title="Appointments & Bookings"
          subtitle="Manage daily schedules & incoming public booking requests"
          actions={
            canPerformAction('createAppointment') ? (
              <Button onClick={() => setIsAddOpen(true)}>
                <Plus className="h-4 w-4" />
                <span>Book Visit</span>
              </Button>
            ) : null
          }
        />

        {/* Sub-Tabs */}
        <SegmentGroup>
          <SegmentTab active={activeSubTab === 'list'} onClick={() => setActiveSubTab('list')} icon={CalendarIcon}>
            Appointments Schedule
          </SegmentTab>

          {canViewBookingRequests && (
            <SegmentTab active={activeSubTab === 'requests'} onClick={() => setActiveSubTab('requests')} icon={Clock}>
              Pending Requests
              {pendingRequestsCount > 0 && (
                <span className="rounded-full bg-danger px-2 py-0.5 text-[10px] font-extrabold text-white">
                  {pendingRequestsCount}
                </span>
              )}
            </SegmentTab>
          )}

          <SegmentTab active={activeSubTab === 'bookingLink'} onClick={() => setActiveSubTab('bookingLink')} icon={QrCode}>
            Public Booking Link & QR
          </SegmentTab>
        </SegmentGroup>

        {/* Sub-Tab 1: Appointments List */}
        {activeSubTab === 'list' && (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
              {!selectedDate && (
                <SegmentGroup>
                  <SegmentTab active={range === 'upcoming'} onClick={() => setRange('upcoming')} icon={CalendarClock}>
                    Upcoming
                  </SegmentTab>
                  <SegmentTab active={range === 'past'} onClick={() => setRange('past')} icon={History}>
                    Past
                  </SegmentTab>
                </SegmentGroup>
              )}
              <input
                type="date"
                aria-label="Show appointments on a day"
                value={selectedDate ?? ''}
                onChange={(e) => router.replace(e.target.value ? `/appointments?date=${e.target.value}` : '/appointments', { scroll: false })}
                className="h-10 cursor-pointer rounded-[10px] border border-line bg-card px-3 text-sm font-medium text-ink-2 transition-colors hover:border-slate-300"
              />
              {selectedDate && (
                <button
                  type="button"
                  onClick={() => router.replace('/appointments')}
                  className="inline-flex h-10 cursor-pointer items-center gap-1.5 rounded-[10px] border border-grove/30 bg-grove-wash px-3 text-xs font-semibold text-grove transition-colors hover:bg-grove/15"
                >
                  {dayTitle.format(new Date(`${selectedDate}T00:00:00`))}
                  <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                  <span className="sr-only">Back to upcoming and past</span>
                </button>
              )}
              </div>
              <span className="text-xs text-muted" data-testid="appointments-count">
                {appointmentsResponse ? countLabel(total, appointmentsResponse.meta.cancelled) : null}
              </span>
            </div>

            <ListToolbar active={list.active} onClear={list.clear}>
              <SortControl
                options={APPOINTMENT_SORT_OPTIONS}
                sort={state.sort}
                order={state.order}
                onChange={(sort, order) => list.update({ sort, order: sort === state.sort ? order : orderForSort(appointmentListConfig(view), sort) })}
              />
              <FilterSelect
                label="Status"
                value={state.filters.status ?? ''}
                options={APPOINTMENT_STATUS_OPTIONS}
                allLabel="All statuses"
                onChange={(v) => list.update({ filters: { status: v } })}
              />
              <FilterSelect
                label="Therapist"
                value={state.filters.therapist ?? ''}
                options={therapists.map((t) => ({ value: t.id, label: t.name }))}
                allLabel="All therapists"
                onChange={(v) => list.update({ filters: { therapist: v } })}
              />
            </ListToolbar>

            {isLoading ? (
              <Card className="p-8 text-center text-sm text-muted">Loading appointments…</Card>
            ) : isError && !appointmentsResponse ? (
              <LoadProblem what="appointments" busy={isFetching} onRetry={() => refetch()} />
            ) : appointments.length === 0 ? (
              <Card className="p-10 text-center">
                <CalendarIcon className="mx-auto h-8 w-8 text-slate-300" />
                <p className="mt-2 text-sm text-muted">
                  {view === 'day' ? 'No appointments on this day.' : view === 'past' ? 'No past appointments.' : 'No upcoming appointments.'}
                </p>
              </Card>
            ) : (
              <Card className="divide-y divide-line-soft">
                {appointments.map((apt) => (
                  <div
                    key={apt.id}
                    data-testid="visit"
                    className="flex flex-col items-start justify-between gap-4 px-5 py-4 lg:flex-row lg:items-center"
                  >
                    <div className="flex min-w-0 items-center gap-4">
                      <div className="w-[5.75rem] shrink-0 rounded-xl bg-canvas px-1.5 py-2 text-center">
                        <p className="whitespace-nowrap font-display text-base font-bold leading-none tabular-nums text-ink">
                          {clinicTime(apt.scheduled_at)}
                        </p>
                        <p className="mt-1 text-[11px] font-medium text-muted">{appointmentDayLabel(apt.scheduled_at)}</p>
                      </div>
                      {/* On a phone the name needs the room. */}
                      <span className="max-sm:hidden">
                        <Avatar name={apt.patient_name} size={40} />
                      </span>
                      <div className="min-w-0">
                        <h3 className="text-[15px] font-semibold text-ink [overflow-wrap:anywhere]">
                          {canOpenPatient ? (
                            <Link href={`/patients/${apt.patient_id}`} className="underline-offset-2 max-md:inline-flex max-md:min-h-10 max-md:items-center hover:text-grove hover:underline">
                              {apt.patient_name || 'Name not available'}
                            </Link>
                          ) : (
                            apt.patient_name || 'Name not available'
                          )}
                        </h3>
                        <div className="mt-0.5 flex flex-wrap items-center gap-x-2 text-xs text-muted">
                          <span className="flex items-center gap-1">
                            <Clock className="h-3.5 w-3.5" />
                            {apt.duration_minutes} mins
                          </span>
                          {apt.therapist_name && (
                            <>
                              <span aria-hidden="true">·</span>
                              <span>{apt.therapist_name}</span>
                            </>
                          )}
                          {apt.appointment_type && (
                            <>
                              <span aria-hidden="true">·</span>
                              <span className="font-semibold capitalize text-logo-teal-ink">{apt.appointment_type}</span>
                            </>
                          )}
                        </div>
                      </div>
                    </div>

                    <div className="flex w-full flex-wrap items-center justify-between gap-2.5 lg:w-auto lg:shrink-0 lg:flex-nowrap lg:justify-end">
                      {/* The server refuses to move a visit that is over. */}
                      {apt.status !== 'cancelled' && apt.status !== 'completed' && (
                        <Button variant="secondary" className="px-3 text-xs md:h-9" onClick={() => setRescheduleAppointment(apt)}>
                          <Clock className="h-3.5 w-3.5" />
                          <span>Reschedule</span>
                        </Button>
                      )}
                      <select
                        value={apt.status}
                        onChange={(e) => handleStatusChange(apt.id, e.target.value as AppointmentStatus)}
                        aria-label="Appointment status"
                        className={cn(
                          'ml-auto h-10 cursor-pointer rounded-[10px] border px-3 text-xs font-semibold md:h-9',
                          STATUS_STYLE[apt.status] ?? 'border-line bg-card text-ink-2',
                        )}
                      >
                        <option value="scheduled">Scheduled</option>
                        <option value="completed">Completed</option>
                        <option value="cancelled">Cancelled</option>
                        <option value="no_show">No Show</option>
                      </select>
                    </div>
                  </div>
                ))}
              </Card>
            )}

            {view !== 'day' && total > APPOINTMENTS_PAGE_SIZE && (
              <div className="flex items-center justify-between gap-3 px-1">
                <span className="text-xs text-muted" data-testid="appointments-range">
                  {pager.first}-{pager.last} of {total}
                </span>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => list.update({ page: Math.max(1, page - 1) })}
                    disabled={page <= 1 || isLoading}
                    aria-label="Previous page"
                    className="grid h-10 w-10 cursor-pointer md:h-8 md:w-8 place-items-center rounded-lg border border-line bg-card text-ink-2 transition-colors hover:bg-canvas disabled:cursor-not-allowed disabled:opacity-40 dark:border-slate-700 dark:bg-slate-800"
                  >
                    <ChevronLeft className="h-4 w-4" />
                  </button>
                  <span className="text-xs font-medium text-ink-2">
                    Page {page} of {pager.pages}
                  </span>
                  <button
                    type="button"
                    onClick={() => list.update({ page: Math.min(pager.pages, page + 1) })}
                    disabled={page >= pager.pages || isLoading}
                    aria-label="Next page"
                    className="grid h-10 w-10 cursor-pointer md:h-8 md:w-8 place-items-center rounded-lg border border-line bg-card text-ink-2 transition-colors hover:bg-canvas disabled:cursor-not-allowed disabled:opacity-40 dark:border-slate-700 dark:bg-slate-800"
                  >
                    <ChevronRight className="h-4 w-4" />
                  </button>
                </div>
              </div>
            )}
          </div>
        )}

        {/* Sub-Tab 2: patient forms from the public link, one queue */}
        {activeSubTab === 'requests' && (
          <div className="space-y-3">
            <p className="text-xs text-muted">
              Forms sent through your booking link. Open each one, check the details and choose the patient.
            </p>
            <FilterSelect
              label="Forms"
              value={requestStatus}
              options={REQUEST_STATUS_OPTIONS}
              allLabel="All forms"
              onChange={(v) => {
                setRequestStatus((v ?? '') as FormRequest['status'] | '');
                setRequestPage(1);
              }}
            />
            {queue.data ? (
              <>
                <RequestQueue
                  requests={queue.data.items}
                  onReview={setReviewing}
                  emptyText={requestStatus === 'pending' ? 'No new patient forms.' : 'No patient forms yet.'}
                />
                {queue.data.total > FORM_REQUESTS_PAGE_SIZE && (
                  <PaginationBar page={requestPage} pageSize={FORM_REQUESTS_PAGE_SIZE} total={queue.data.total} onPageChange={setRequestPage} />
                )}
              </>
            ) : queue.isError ? (
              <LoadProblem what="patient forms" busy={queue.isFetching} onRetry={() => queue.refetch()} />
            ) : (
              <Card className="p-8 text-center text-sm text-muted">Loading patient forms…</Card>
            )}
          </div>
        )}

        {/* Sub-Tab 3: Public Booking Link & QR Code */}
        {activeSubTab === 'bookingLink' && <BookingLinkCard url={bookingUrl} clinicName={clinicName} />}

        {/* Add Appointment Drawer */}
        <AddAppointmentSlideOver isOpen={isAddOpen} onClose={() => setIsAddOpen(false)} defaultDate={selectedDate} />

        {/* Reschedule Appointment Drawer */}
        <RescheduleSlideOver
          isOpen={!!rescheduleAppointment}
          onClose={() => setRescheduleAppointment(null)}
          appointment={rescheduleAppointment}
        />

        <RequestReviewSlideOver
          request={reviewing}
          onClose={() => setReviewing(null)}
          onChanged={() => queryClient.invalidateQueries({ queryKey: FORM_REQUESTS_QUERY_KEY })}
        />
      </div>
    </AppShell>
  );
}
