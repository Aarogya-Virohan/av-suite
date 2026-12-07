'use client';

import React, { useState } from 'react';
import { AppShell } from '../../../components/layout/AppShell';
import { useAppointmentList, useAssignableTherapists, useUpdateAppointmentStatus } from '../../../features/appointments/api';
import {
  appointmentDayLabel,
  appointmentListQuery,
  APPOINTMENTS_PAGE_SIZE,
  pageInfo,
  type AppointmentListView,
  type AppointmentStatusFilter,
} from '../../../features/appointments/listing';
import { useClinicSettings } from '../../../features/settings/api';
import { AddAppointmentSlideOver } from '../../../features/appointments/components/AddAppointmentSlideOver';
import { RescheduleSlideOver } from '../../../features/appointments/components/RescheduleSlideOver';
import { AgeDobSlideOver } from '../../../features/patients/components/AgeDobSlideOver';
import { isAgeDobMissingMessage, type AgeDobBody } from '../../../features/patients/ageDob';
import { WhatsAppButton } from '../../../components/ui/WhatsAppButton';
import { AppointmentStatus, Appointment } from '../../../types/api';
import { Plus, Calendar as CalendarIcon, CalendarClock, ChevronLeft, History, ChevronRight, Clock, CheckCircle2, XCircle, Copy, ExternalLink, QrCode, Phone } from 'lucide-react';
import { QRCodeCanvas } from 'qrcode.react';
import { toast } from 'sonner';
import { apiClient } from '../../../lib/api-client';
import { useAuthStore } from '../../../store';
import { canAccessModule, canPerformAction, hasCapability, usePermissionSubscription } from '../../../config/permissions';
import { AccessRestricted } from '../../../components/ui/AccessRestricted';
import { Avatar, Badge, type BadgeTone, Button, Card, PageHeader, SegmentGroup, SegmentTab } from '../../../components/ui/brand';
import { cn } from '../../../lib/cn';
import { orderForSort, useListState, type ListStateConfig } from '../../../lib/list-state';
import { FilterSelect, ListToolbar, SortControl } from '../../../components/ui/ListControls';
import { useRouter, useSearchParams } from 'next/navigation';
import { localToday } from '../../../lib/datetime';
import { BASE_PATH } from '../../../lib/hub';
import { displayPhone } from '../../../lib/phone';

const dayTitle = new Intl.DateTimeFormat('en-IN', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' });
const isDateParam = (v: string | null): v is string => !!v && /^\d{4}-\d{2}-\d{2}$/.test(v) && !Number.isNaN(new Date(`${v}T00:00:00`).getTime());

const STATUS_STYLE: Record<string, string> = {
  scheduled: 'bg-info-wash text-info border-info/20',
  completed: 'bg-ok-wash text-ok border-ok/20',
  cancelled: 'bg-danger-wash text-danger border-danger/20',
  no_show: 'bg-warn-wash text-warn border-warn/20',
};

const REQUEST_TONE: Record<BookingRequest['status'], BadgeTone> = {
  pending: 'warn',
  approved: 'ok',
  rejected: 'danger',
};

function apptTime(iso: string): string {
  return new Intl.DateTimeFormat('en-IN', { hour: '2-digit', minute: '2-digit', hour12: false }).format(new Date(iso));
}

interface BookingRequest {
  id: string;
  name: string;
  phone: string;
  preferred_date: string;
  preferred_slot: string;
  chief_complaint: string;
  age?: number | null;
  notes?: string;
  status: 'pending' | 'approved' | 'rejected';
  created_at: string;
}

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
  const { data: appointmentsResponse, isLoading, isError } = useAppointmentList(listQuery, isAllowed);
  const appointments: Appointment[] = appointmentsResponse?.data || [];
  const total = appointmentsResponse?.meta.total ?? 0;
  const pager = pageInfo(page, APPOINTMENTS_PAGE_SIZE, total, appointments.length);
  const [requests, setRequests] = useState<BookingRequest[]>([]);

  const canViewBookingRequests = hasCapability('booking.view');

  // Pending booking requests used to load once, so new public requests only
  // showed after a page refresh. They now refresh every 60 s while the tab is
  // visible and when the user comes back to the tab.
  React.useEffect(() => {
    if (!canViewBookingRequests) return;
    let first = true;
    const fetchRequests = async () => {
      try {
        const res = await apiClient.get('/appointment-requests');
        setRequests(res.data?.data || res.data || []);
      } catch {
        // First load: stay empty rather than show mock data. Later polls keep
        // the list on screen if one request fails.
        if (first) setRequests([]);
      } finally {
        first = false;
      }
    };
    fetchRequests();
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') fetchRequests();
    }, 60_000);
    const onVisible = () => {
      if (document.visibilityState === 'visible') fetchRequests();
    };
    document.addEventListener('visibilitychange', onVisible);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, [canViewBookingRequests]);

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
  const [showQr, setShowQr] = useState(false);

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

  // CRM batch 2: a new patient needs an age or date of birth. The request's own
  // age is used when it has one; otherwise the server says so and staff are asked.
  const [ageRequest, setAgeRequest] = useState<BookingRequest | null>(null);
  const [ageSaving, setAgeSaving] = useState(false);

  const handleApproveRequest = async (req: BookingRequest, ageDob?: AgeDobBody) => {
    try {
      const userId = useAuthStore.getState().userId;
      setAgeSaving(!!ageDob);
      await apiClient.post(`/appointment-requests/${req.id}/approve`, {
        therapist_id: userId || undefined,
        duration_minutes: 30,
        ...(ageDob ?? {}),
      });
      setAgeRequest(null);

      // Refetch requests from backend to reflect actual state
      const res = await apiClient.get('/appointment-requests');
      setRequests(res.data?.data || res.data || []);
      toast.success(`Request approved! Appointment created for ${req.name}`);
    } catch (err: any) {
      console.error(err);
      if (isAgeDobMissingMessage(err?.message)) {
        setAgeRequest(req);
        return;
      }
      toast.error(err?.message || 'Failed to approve request');
    } finally {
      setAgeSaving(false);
    }
  };

  const handleRejectRequest = async (req: BookingRequest) => {
    try {
      await apiClient.post(`/appointment-requests/${req.id}/reject`);

      // Refetch requests from backend to reflect actual state
      const res = await apiClient.get('/appointment-requests');
      setRequests(res.data?.data || res.data || []);
      toast.success(`Request rejected`);
    } catch (err: any) {
      console.error(err);
      toast.error(err?.message || 'Failed to reject request');
    }
  };

  const handleSaveBookingUrl = (url: string) => {
    // URL is now read-only and dynamically generated based on clinic name
  };

  const pendingRequestsCount = requests.filter((r) => r.status === 'pending').length;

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
                {total} {total === 1 ? 'appointment' : 'appointments'}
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
            ) : isError ? (
              <Card className="p-8 text-center text-sm text-danger">Could not load appointments. Please refresh the page.</Card>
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
                    className="flex flex-col items-start justify-between gap-4 px-5 py-4 md:flex-row md:items-center"
                  >
                    <div className="flex min-w-0 items-center gap-4">
                      <div className="w-[76px] shrink-0 rounded-xl bg-canvas px-2 py-2 text-center">
                        <p className="font-display text-lg font-bold leading-none tabular-nums text-ink">
                          {apptTime(apt.scheduled_at)}
                        </p>
                        <p className="mt-1 text-[11px] font-medium text-muted">{appointmentDayLabel(apt.scheduled_at)}</p>
                      </div>
                      <Avatar name={apt.patient_name} size={40} />
                      <div className="min-w-0">
                        <h3 className="truncate text-[15px] font-semibold text-ink">
                          {apt.patient_name || `Patient ID: ${apt.patient_id}`}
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

                    <div className="flex w-full items-center justify-between gap-2.5 md:w-auto md:justify-end">
                      <Button variant="secondary" className="h-9 px-3 text-xs" onClick={() => setRescheduleAppointment(apt)}>
                        <Clock className="h-3.5 w-3.5" />
                        <span>Reschedule</span>
                      </Button>
                      <select
                        value={apt.status}
                        onChange={(e) => handleStatusChange(apt.id, e.target.value as AppointmentStatus)}
                        aria-label="Appointment status"
                        className={cn(
                          'h-9 cursor-pointer rounded-[10px] border px-3 text-xs font-semibold',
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
                    className="grid h-8 w-8 cursor-pointer place-items-center rounded-lg border border-line bg-card text-ink-2 transition-colors hover:bg-canvas disabled:cursor-not-allowed disabled:opacity-40 dark:border-slate-700 dark:bg-slate-800"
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
                    className="grid h-8 w-8 cursor-pointer place-items-center rounded-lg border border-line bg-card text-ink-2 transition-colors hover:bg-canvas disabled:cursor-not-allowed disabled:opacity-40 dark:border-slate-700 dark:bg-slate-800"
                  >
                    <ChevronRight className="h-4 w-4" />
                  </button>
                </div>
              </div>
            )}
          </div>
        )}

        {/* Sub-Tab 2: Pending Booking Requests */}
        {activeSubTab === 'requests' && (
          <div className="space-y-3">
            <p className="text-xs text-muted">
              Incoming appointment requests from the public booking form. Approving auto-creates confirmed appointment & patient records.
            </p>

            {requests.length === 0 ? (
              <Card className="p-10 text-center">
                <Clock className="mx-auto h-8 w-8 text-slate-300" />
                <p className="mt-2 text-sm text-muted">No public booking requests found.</p>
              </Card>
            ) : (
              <div className="space-y-3">
                {requests.map((req) => (
                  <Card
                    key={req.id}
                    className="flex flex-col items-start justify-between gap-4 p-5 md:flex-row md:items-center"
                  >
                    <div className="flex min-w-0 gap-4">
                      <Avatar name={req.name} size={40} />
                      <div className="min-w-0 space-y-2">
                        <div className="flex items-center gap-2.5">
                          <h3 className="text-[15px] font-semibold text-ink">{req.name}</h3>
                          <Badge tone={REQUEST_TONE[req.status] ?? 'neutral'} className="capitalize">
                            {req.status}
                          </Badge>
                        </div>

                        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-xs text-muted">
                          <span className="flex items-center gap-1">
                            <Phone className="h-3.5 w-3.5" />
                            <strong className="font-semibold text-ink-2">{displayPhone(req.phone)}</strong>
                          </span>
                          <WhatsAppButton phone={req.phone} name={req.name} />
                          <span aria-hidden="true">·</span>
                          <span>
                            Service: <strong className="font-semibold text-ink-2">{req.notes ? req.notes.replace('Service Requested: ', '') : 'Consultation'}</strong>
                          </span>
                          <span aria-hidden="true">·</span>
                          <span>
                            Slot: <strong className="font-semibold text-ink-2">{req.preferred_date} at {req.preferred_slot}</strong>
                          </span>
                        </div>

                        <p className="rounded-lg border border-line bg-canvas px-3 py-2 text-xs text-ink-2">
                          <strong className="font-semibold text-ink">Complaint:</strong> {req.chief_complaint}
                        </p>
                      </div>
                    </div>

                    {req.status === 'pending' && (
                      <div className="flex items-center gap-2">
                        <button
                          onClick={() => handleRejectRequest(req)}
                          className="flex h-9 cursor-pointer items-center gap-1.5 rounded-[10px] bg-danger-wash px-3 text-xs font-semibold text-danger transition-colors hover:bg-[#f7d6d1]"
                        >
                          <XCircle className="h-4 w-4" />
                          <span>Reject</span>
                        </button>
                        <Button className="h-9 px-3.5 text-xs" onClick={() => handleApproveRequest(req)}>
                          <CheckCircle2 className="h-4 w-4" />
                          <span>Approve & Book</span>
                        </Button>
                      </div>
                    )}
                  </Card>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Sub-Tab 3: Public Booking Link & QR Code */}
        {activeSubTab === 'bookingLink' && (
          <Card className="max-w-2xl space-y-6 p-6">
            <div className="relative space-y-4 overflow-hidden rounded-2xl bg-[radial-gradient(90%_120%_at_100%_0%,#1d5a5a_0%,rgba(29,90,90,0)_55%),linear-gradient(135deg,#0b1238_0%,#13235a_60%,#1b4a54_100%)] p-6 text-white shadow-hero">
              <span
                aria-hidden="true"
                className="pointer-events-none absolute -right-8 -top-10 h-28 w-28 rounded-full bg-gradient-to-br from-fresh to-[#0b665a] opacity-50"
              />
              <h3 className="relative text-lg font-bold">Public Appointment Booking Link</h3>
              <p className="relative text-xs text-[#c3c9e6]">
                Share this URL with patients on WhatsApp, Instagram bio, or print the QR Code for your clinic reception.
              </p>

              <div className="relative flex items-center gap-2">
                <input
                  type="text"
                  value={bookingUrl ?? 'Loading your booking link...'}
                  readOnly
                  aria-label="Public booking link"
                  className="flex-1 cursor-not-allowed rounded-[10px] border border-white/20 bg-white/10 px-3 py-2 text-xs text-white focus:outline-none"
                />
                <button
                  onClick={() => {
                    if (!bookingUrl) return;
                    navigator.clipboard.writeText(bookingUrl);
                    toast.success('Booking link copied to clipboard!');
                  }}
                  disabled={!bookingUrl}
                  className="flex cursor-pointer items-center gap-1.5 rounded-[10px] bg-lime px-3.5 py-2 text-xs font-bold text-midnight transition-colors hover:bg-[#d3ff9a] disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <Copy className="h-3.5 w-3.5" />
                  <span>Copy</span>
                </button>
                <a
                  href={bookingUrl ?? undefined}
                  aria-disabled={!bookingUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="flex cursor-pointer items-center gap-1 rounded-[10px] bg-white/15 px-3 py-2 text-xs font-bold text-white hover:bg-white/25"
                >
                  <ExternalLink className="h-3.5 w-3.5" />
                  <span>Preview</span>
                </a>
              </div>
            </div>

            {/* QR Code Action */}
            <div className="space-y-4">
              <Button variant="secondary" onClick={() => setShowQr((prev) => !prev)}>
                <QrCode className="h-4 w-4" />
                <span>{showQr ? 'Hide QR Code' : 'Generate & Display QR Code'}</span>
              </Button>

              {showQr && bookingUrl && (
                <div className="flex items-center gap-6 rounded-2xl border border-line bg-canvas p-6">
                  <div className="flex h-32 w-32 items-center justify-center rounded-xl border border-line bg-white p-2 shadow-card">
                    <QRCodeCanvas value={bookingUrl} size={110} fgColor="#0b1238" />
                  </div>
                  <div className="space-y-1 text-xs text-muted">
                    <p className="text-sm font-bold text-ink">Scan to Book</p>
                    <p>Patients can scan this QR code with their mobile cameras to launch the public booking form directly.</p>
                  </div>
                </div>
              )}
            </div>
          </Card>
        )}

        {/* Add Appointment Drawer */}
        <AddAppointmentSlideOver isOpen={isAddOpen} onClose={() => setIsAddOpen(false)} defaultDate={selectedDate} />

        {/* Reschedule Appointment Drawer */}
        <RescheduleSlideOver
          isOpen={!!rescheduleAppointment}
          onClose={() => setRescheduleAppointment(null)}
          appointment={rescheduleAppointment}
        />

        <AgeDobSlideOver
          isOpen={!!ageRequest}
          title="Age or date of birth"
          subtitle={ageRequest?.name}
          confirmLabel="Approve & Book"
          saving={ageSaving}
          onClose={() => setAgeRequest(null)}
          onConfirm={(body) => ageRequest && handleApproveRequest(ageRequest, body)}
        />
      </div>
    </AppShell>
  );
}
