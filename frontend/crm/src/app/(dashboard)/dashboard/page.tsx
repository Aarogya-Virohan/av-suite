'use client';

import React from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { AppShell } from '../../../components/layout/AppShell';
import {
  Users,
  Calendar,
  IndianRupee,
  UserCheck,
  Loader2,
  Stethoscope,
  CheckCircle2,
  Receipt,
} from 'lucide-react';
import { useAnalyticsOverview, useMyPerformance } from '../../../features/analytics/api';
import { useAppointmentList } from '../../../features/appointments/api';
import { addDays, appointmentDayLabel, APPOINTMENTS_DAY_LIMIT, orderForDashboard } from '../../../features/appointments/listing';
import { localToday } from '../../../lib/datetime';
import { useLeads } from '../../../features/leads/api';
import { isActiveLead } from '../../../features/leads/leadView';
import { narrowVisitCards } from '../../../features/leads/narrowCards';
import { LoadError } from '../../../features/leads/components/LoadError';
import { FitAmount } from '../../../features/analytics/FitAmount';
import { usePatients } from '../../../features/patients/api';
import { useAuthStore } from '../../../store';
import { TOOLS, useEnabledProducts, visibleToolState } from '../../../features/hub/tools';
import { PriorityContactsCard } from '../../../features/screening/PriorityContacts';
import { crmKnownMissing } from '../../../features/hub/home';
import { canAccessModule, hasCapability } from '../../../config/permissions';
import { AccessRestricted } from '../../../components/ui/AccessRestricted';
import { formatMoney } from '../../../lib/money';
import { cn } from '../../../lib/cn';
import { cardTable } from '../../../components/ui/card-table';
import {
  Avatar,
  Badge,
  type BadgeTone,
  type IconTone,
  Card,
  CardHeader,
  KpiCard,
  PageHeader,
} from '../../../components/ui/brand';
import type { Appointment, Lead } from '../../../types/api';

const APPOINTMENT_TONE: Record<string, BadgeTone> = {
  scheduled: 'info',
  completed: 'ok',
  cancelled: 'danger',
  no_show: 'warn',
};

const LEAD_TONE: Record<string, BadgeTone> = {
  new: 'info',
  contacted: 'active',
  qualified: 'warn',
  converted: 'ok',
  lost: 'neutral',
};

function humanise(value: string): string {
  return value.replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase());
}

function greetingFor(hour: number): string {
  if (hour < 12) return 'Good morning';
  if (hour < 17) return 'Good afternoon';
  return 'Good evening';
}

const timeFormat = new Intl.DateTimeFormat('en-US', {
  hour: '2-digit',
  minute: '2-digit',
  hour12: true,
  timeZone: 'Asia/Kolkata',
});

/** "06:00 PM", India time, whatever zone the device is set to. */
function formatTime(iso: string): string {
  return timeFormat.format(new Date(iso));
}

/** A number that could not be loaded is a dash, never 0. */
const NO_VALUE = '–';

interface Tile {
  label: string;
  icon: React.ElementType;
  tone: IconTone;
  value: React.ReactNode;
}

const amount = (value: string | null | undefined) =>
  value == null ? NO_VALUE : <FitAmount>{formatMoney(value)}</FitAmount>;

/** The first tile is the highlighted one. The columns follow the number of tiles, so no gap is left. */
function KpiTiles({ tiles }: { tiles: Tile[] }) {
  const n = tiles.length;
  if (n === 0) return null;
  const columns = n === 1 ? 'md:max-w-md' : cn('md:grid-cols-2', n % 4 === 0 ? 'xl:grid-cols-4' : n > 2 && 'xl:grid-cols-3');
  const first = cn(n > 1 && n % 2 === 1 && 'md:col-span-2', n === 3 && 'xl:col-span-1');
  return (
    <div className={cn('grid grid-cols-1 gap-4', columns)}>
      {tiles.map((tile, index) => (
        <KpiCard key={tile.label} {...tile} hero={index === 0} className={cn('@container', index === 0 && first)} />
      ))}
    </div>
  );
}

function CardState({ loading, what, onRetry, retrying }: { loading: boolean; what: string; onRetry: () => void; retrying: boolean }) {
  return loading ? (
    <div className="flex justify-center py-10">
      <Loader2 className="h-6 w-6 animate-spin text-grove" aria-label={`Loading ${what}`} />
    </div>
  ) : (
    <LoadError what={what} onRetry={onRetry} retrying={retrying} />
  );
}

function AppointmentsCard({ items, state }: { items: Appointment[]; /** Shown instead of the list while there is none to show. */ state: React.ReactNode }) {
  // Already ordered: upcoming soonest first, then the most recent past ones.
  const rows = items;
  return (
    <Card className="p-5">
      <CardHeader
        title="Appointments"
        action={
          <Link href="/appointments" className="text-[12.5px] font-semibold text-grove hover:underline">
            View all
          </Link>
        }
      />
      {state ?? (rows.length === 0 ? (
        <p className="py-10 text-center text-sm text-muted">No appointments yet.</p>
      ) : (
        <div className="@container">
        <table role="table" className={cn('w-full border-collapse text-[13.5px]', cardTable.table, narrowVisitCards.table)}>
          <thead role="rowgroup" className={cn(cardTable.thead, narrowVisitCards.thead)}>
            <tr role="row" className="border-b border-line text-left text-[11.5px] font-semibold uppercase tracking-wide text-muted">
              <th role="columnheader" className="w-[92px] py-2 font-semibold">Time</th>
              <th role="columnheader" className="py-2 font-semibold">Patient</th>
              <th role="columnheader" className="py-2 font-semibold">Therapist</th>
              <th role="columnheader" className="w-[130px] py-2 font-semibold">Status</th>
            </tr>
          </thead>
          <tbody role="rowgroup" className={cn(cardTable.tbody, narrowVisitCards.tbody)}>
            {rows.map((appt) => (
              <tr key={appt.id} role="row" className={cn('border-b border-line-soft last:border-b-0', cardTable.row, narrowVisitCards.row)}>
                <td role="cell" data-label="Time" className={cn('py-2.5 align-middle', cardTable.cell, cardTable.cellLabel, narrowVisitCards.cell, narrowVisitCards.cellLabel)}>
                  <div className={cn(cardTable.value, narrowVisitCards.value)}>
                    <p className="font-semibold tabular-nums text-ink">{formatTime(appt.scheduled_at)}</p>
                    <p className="text-[11.5px] text-slate-400">
                      {appointmentDayLabel(appt.scheduled_at)} · {appt.duration_minutes} min
                    </p>
                  </div>
                </td>
                <td role="cell" data-label="Patient" className={cn('py-2.5 align-middle', cardTable.cell, cardTable.cellLabel, narrowVisitCards.cell, narrowVisitCards.cellLabel)}>
                  <div className={cn(cardTable.value, narrowVisitCards.value)}>
                    <div className="flex items-center gap-2.5">
                      <Avatar name={appt.patient_name} size={32} />
                      <span className="font-semibold text-ink">{appt.patient_name || 'Patient'}</span>
                    </div>
                  </div>
                </td>
                <td role="cell" data-label="Therapist" className={cn('py-2.5 align-middle', cardTable.cell, cardTable.cellLabel, narrowVisitCards.cell, narrowVisitCards.cellLabel)}>
                  <div className={cn(cardTable.value, narrowVisitCards.value)}>
                    <div className="flex items-center gap-2 text-ink-2">
                      <Avatar name={appt.therapist_name} size={24} />
                      {appt.therapist_name || 'Unassigned'}
                    </div>
                  </div>
                </td>
                <td role="cell" data-label="Status" className={cn('py-2.5 align-middle', cardTable.cell, cardTable.cellLabel, narrowVisitCards.cell, narrowVisitCards.cellLabel)}>
                  <div className={cn(cardTable.value, narrowVisitCards.value)}>
                    <Badge tone={APPOINTMENT_TONE[appt.status] ?? 'neutral'}>{humanise(appt.status)}</Badge>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      ))}
    </Card>
  );
}

function LeadsCard({ items, state }: { items: Lead[]; state: React.ReactNode }) {
  const rows = items.slice(0, 5);
  return (
    <Card className="p-5">
      <CardHeader
        title="Recent leads"
        action={
          <Link href="/leads" className="text-[12.5px] font-semibold text-grove hover:underline">
            View all
          </Link>
        }
      />
      {state ?? (rows.length === 0 ? (
        <p className="py-8 text-center text-sm text-muted">No leads yet.</p>
      ) : (
        <ul>
          {rows.map((lead) => (
            <li key={lead.id} className="flex items-center gap-3 border-b border-line-soft py-2.5 last:border-b-0">
              <Avatar name={lead.name} size={32} />
              <div className="min-w-0 flex-1">
                <p className="font-semibold text-ink [overflow-wrap:anywhere]">{lead.name}</p>
                <p className="truncate text-xs text-muted">{lead.source ? humanise(lead.source) : 'Direct'}</p>
              </div>
              <Badge tone={LEAD_TONE[lead.stage] ?? 'neutral'}>{humanise(lead.stage)}</Badge>
            </li>
          ))}
        </ul>
      ))}
    </Card>
  );
}

/** Pages that give the dashboard nothing to show. */
const OTHER_MODULES = ['billing', 'analytics', 'therapists', 'recycleBin', 'settings'] as const;

export default function DashboardPage() {
  const router = useRouter();
  const capabilities = useAuthStore((state) => state.capabilities);
  // A clinic without CRM goes to Home. No CRM query runs until the plan is known.
  const isAuthenticated = useAuthStore((state) => state.isAuthenticated);
  const { data: enabledProducts, isPending: isPlanPending, isError: isPlanError } = useEnabledProducts(isAuthenticated);
  const crmMissing = crmKnownMissing(enabledProducts);
  const crmReady = (!isPlanPending || isPlanError) && !crmMissing;
  React.useEffect(() => {
    if (crmMissing) router.replace('/home');
  }, [crmMissing, router]);
  const canViewFinancials =
    Object.prototype.hasOwnProperty.call(capabilities, 'analytics.clinic_financials') &&
    hasCapability('analytics.clinic_financials');
  const canViewMyPerf =
    Object.prototype.hasOwnProperty.call(capabilities, 'analytics.my_performance') &&
    hasCapability('analytics.my_performance');
  const canViewAppts =
    Object.prototype.hasOwnProperty.call(capabilities, 'appointments.view') &&
    hasCapability('appointments.view');
  const canViewLeads =
    Object.prototype.hasOwnProperty.call(capabilities, 'leads.view') &&
    hasCapability('leads.view');
  const canViewPatients =
    Object.prototype.hasOwnProperty.call(capabilities, 'patients.view') &&
    hasCapability('patients.view');

  // Admin / financial overview query
  const { data: overview, isLoading: isOverviewLoading, isFetching: isOverviewFetching, refetch: refetchOverview } =
    useAnalyticsOverview({ enabled: crmReady && canViewFinancials });
  const overviewData = overview?.data;

  // Therapist personal clinical performance query
  const { data: myPerf, isLoading: isPerfLoading, isFetching: isPerfFetching, refetch: refetchPerf } =
    useMyPerformance('month', crmReady && canViewMyPerf && !canViewFinancials);

  // Operational queries
  // Server lists by India day (D-028): all of today (one day is small), the
  // next 7 from tomorrow, and the 7 most recent before today. Today is read
  // whole because its earlier visits are already past and would otherwise
  // fill a "from today" list. It used to load the 50 oldest appointments of
  // the clinic, so after 50 visits the card showed only old ones.
  const today = localToday();
  const todayQuery = useAppointmentList(
    { date: today, order: 'asc', offset: 0, limit: APPOINTMENTS_DAY_LIMIT },
    crmReady && canViewAppts,
  );
  const upcomingQuery = useAppointmentList(
    { start_date: addDays(today, 1), order: 'asc', offset: 0, limit: 7 },
    crmReady && canViewAppts,
  );
  const recentQuery = useAppointmentList(
    { end_date: addDays(today, -1), order: 'desc', offset: 0, limit: 7 },
    crmReady && canViewAppts,
  );
  // "Scheduled Appointments" KPI: scheduled visits from today on. It showed
  // the total of every appointment ever made, completed and cancelled too.
  const { data: scheduledRes, isLoading: isScheduledLoading } = useAppointmentList(
    { start_date: today, status: 'scheduled', offset: 0, limit: 1 },
    crmReady && canViewAppts,
  );
  const visitQueries = [todayQuery, upcomingQuery, recentQuery];
  const isVisitsLoading = visitQueries.some((q) => q.isLoading);
  const isApptsLoading = isVisitsLoading || isScheduledLoading;
  const leadsQuery = useLeads(undefined, crmReady && canViewLeads);
  const { data: leads, isLoading: isLeadsLoading } = leadsQuery;
  const { data: patientsRes, isLoading: isPatientsLoading } = usePatients(undefined, 1, 1, crmReady && canViewPatients);

  // Greeting is computed after mount so the static render and the client agree.
  const [greeting, setGreeting] = React.useState('Welcome back');
  React.useEffect(() => {
    setGreeting(greetingFor(new Date().getHours()));
  }, []);

  if (!canAccessModule('dashboard')) {
    return <AccessRestricted />;
  }

  // Plan not known yet, or on the way to Home: show only a loader, never CRM screens.
  if (!crmReady) {
    return (
      <AppShell>
        <div className="flex h-64 items-center justify-center">
          <Loader2 className="h-8 w-8 animate-spin text-grove" />
        </div>
      </AppShell>
    );
  }

  const isLoading = canViewFinancials
    ? isOverviewLoading
    : canViewMyPerf
    ? isPerfLoading
    : ((canViewAppts && isApptsLoading) || (canViewLeads && isLeadsLoading) || (canViewPatients && isPatientsLoading));

  const appointments: Appointment[] = orderForDashboard(visitQueries.map((q) => q.data?.data ?? []));
  const leadItems: Lead[] = leads ?? [];

  // Every tile belongs to an access area. A tile of an area that is switched
  // off is left out: its 0 looked like a real number (LIVE-D16).
  const tiles: Tile[] = [];
  if (canViewFinancials) {
    const { revenue, patients, appointments: visits, leads: leadStats } = overviewData ?? {};
    tiles.push({ label: 'Collected This Month', icon: IndianRupee, tone: 'grove', value: amount(revenue?.collected_amount_in_period) });
    if (canViewPatients) tiles.push({ label: 'Total Patients', icon: Users, tone: 'teal', value: patients?.total_patients ?? NO_VALUE });
    if (canViewAppts) tiles.push({ label: "Today's Appointments", icon: Calendar, tone: 'info', value: visits?.today_appointments ?? NO_VALUE });
    tiles.push({ label: 'Billed This Month', icon: Receipt, tone: 'grove', value: amount(revenue?.billed_amount_in_period) });
    tiles.push({ label: 'Outstanding (All Time)', icon: IndianRupee, tone: 'danger', value: amount(revenue?.outstanding_amount) });
    if (canViewLeads) tiles.push({ label: 'Total Leads', icon: UserCheck, tone: 'warn', value: leadStats?.total_leads ?? NO_VALUE });
  } else if (canViewMyPerf) {
    const mine = myPerf?.data;
    if (canViewAppts) {
      tiles.push({ label: "Today's Visits", icon: Calendar, tone: 'info', value: mine?.today_appointments ?? NO_VALUE });
      tiles.push({ label: 'Completed This Month', icon: CheckCircle2, tone: 'grove', value: mine?.completed_appointments_in_period ?? NO_VALUE });
    }
    if (hasCapability('treatments.view')) {
      tiles.push({ label: 'Treatment Sessions', icon: Stethoscope, tone: 'teal', value: mine?.treatment_sessions_in_period ?? NO_VALUE });
    }
    if (canViewPatients) tiles.push({ label: 'Patients Seen', icon: Users, tone: 'info', value: mine?.patients_seen_in_period ?? NO_VALUE });
  } else {
    if (canViewPatients) tiles.push({ label: 'Total Patients', icon: Users, tone: 'teal', value: patientsRes?.meta?.total ?? NO_VALUE });
    if (canViewAppts) tiles.push({ label: 'Scheduled Appointments', icon: Calendar, tone: 'info', value: scheduledRes?.meta.total ?? NO_VALUE });
    if (canViewLeads) tiles.push({ label: 'Active Leads', icon: UserCheck, tone: 'warn', value: leads ? leads.filter(isActiveLead).length : NO_VALUE });
  }
  // The money and My Performance numbers come from one request each: without it, one message instead of a row of dashes.
  const numbersFailed = !isLoading && tiles.length > 0 && (canViewFinancials ? !overviewData : canViewMyPerf && !myPerf?.data);

  const hasLists = canViewAppts || canViewLeads;
  const hasAnyDashboardView = tiles.length > 0 || hasLists;
  const showLists = !isLoading && hasLists;
  // Only Billing, only tools and so on: there is access, just nothing for this page (LIVE-D21).
  const hasOtherAccess =
    OTHER_MODULES.some((m) => canAccessModule(m)) ||
    TOOLS.some((tool) => visibleToolState(tool, enabledProducts, capabilities)?.kind === 'open');

  return (
    <AppShell>
      <div className="space-y-5">
        <PageHeader
          title={greeting}
          subtitle="Your clinic today"
        />

        <PriorityContactsCard />

        {!hasAnyDashboardView ? (
          <Card className="space-y-3 p-8 text-center">
            <h3 className="text-lg font-bold text-ink">Nothing to show yet</h3>
            <p className="mx-auto max-w-md text-sm text-muted">
              {hasOtherAccess
                ? 'There are no numbers for you on this page. Open what you need from the menu.'
                : 'Your account has no access areas switched on. Ask your admin.'}
            </p>
          </Card>
        ) : isLoading ? (
          <div className="flex h-64 items-center justify-center">
            <Loader2 className="h-8 w-8 animate-spin text-grove" />
          </div>
        ) : numbersFailed ? (
          <Card>
            <LoadError
              what="your numbers"
              onRetry={() => (canViewFinancials ? refetchOverview() : refetchPerf())}
              retrying={isOverviewFetching || isPerfFetching}
            />
          </Card>
        ) : (
          <KpiTiles tiles={tiles} />
        )}

        {showLists && (
          <div
            className={
              canViewAppts && canViewLeads ? 'grid grid-cols-1 gap-4 xl:grid-cols-[1.85fr_1fr]' : 'grid grid-cols-1 gap-4'
            }
          >
            {canViewAppts && (
              <AppointmentsCard
                items={appointments}
                state={
                  visitQueries.every((q) => q.data) ? null : (
                    <CardState
                      what="appointments"
                      loading={isVisitsLoading}
                      retrying={visitQueries.some((q) => q.isFetching)}
                      onRetry={() => visitQueries.forEach((q) => !q.data && q.refetch())}
                    />
                  )
                }
              />
            )}
            {canViewLeads && (
              <LeadsCard
                items={leadItems}
                state={
                  leads ? null : (
                    <CardState what="leads" loading={isLeadsLoading} retrying={leadsQuery.isFetching} onRetry={() => leadsQuery.refetch()} />
                  )
                }
              />
            )}
          </div>
        )}
      </div>
    </AppShell>
  );
}
