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
  TrendingUp,
  CheckCircle2,
  Receipt,
  AlertCircle,
} from 'lucide-react';
import { useAnalyticsOverview, useMyPerformance } from '../../../features/analytics/api';
import { useAppointmentList } from '../../../features/appointments/api';
import { addDays, appointmentDayLabel, APPOINTMENTS_DAY_LIMIT, orderForDashboard } from '../../../features/appointments/listing';
import { localToday } from '../../../lib/datetime';
import { useLeads } from '../../../features/leads/api';
import { usePatients } from '../../../features/patients/api';
import { useAuthStore } from '../../../store';
import { useEnabledProducts } from '../../../features/hub/tools';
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

function formatTime(iso: string): string {
  return new Intl.DateTimeFormat('en-IN', { hour: '2-digit', minute: '2-digit', hour12: false }).format(
    new Date(iso),
  );
}

function AppointmentsCard({ items }: { items: Appointment[] }) {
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
      {rows.length === 0 ? (
        <p className="py-10 text-center text-sm text-muted">No appointments yet.</p>
      ) : (
        <table role="table" className={cn('w-full border-collapse text-[13.5px]', cardTable.table)}>
          <thead role="rowgroup" className={cardTable.thead}>
            <tr role="row" className="border-b border-line text-left text-[11.5px] font-semibold uppercase tracking-wide text-muted">
              <th role="columnheader" className="w-[92px] py-2 font-semibold">Time</th>
              <th role="columnheader" className="py-2 font-semibold">Patient</th>
              <th role="columnheader" className="py-2 font-semibold">Therapist</th>
              <th role="columnheader" className="w-[130px] py-2 font-semibold">Status</th>
            </tr>
          </thead>
          <tbody role="rowgroup" className={cardTable.tbody}>
            {rows.map((appt) => (
              <tr key={appt.id} role="row" className={cn('border-b border-line-soft last:border-b-0', cardTable.row)}>
                <td role="cell" data-label="Time" className={cn('py-2.5 align-middle', cardTable.cell, cardTable.cellLabel)}>
                  <div className={cardTable.value}>
                    <p className="font-semibold tabular-nums text-ink">{formatTime(appt.scheduled_at)}</p>
                    <p className="text-[11.5px] text-slate-400">
                      {appointmentDayLabel(appt.scheduled_at)} · {appt.duration_minutes} min
                    </p>
                  </div>
                </td>
                <td role="cell" data-label="Patient" className={cn('py-2.5 align-middle', cardTable.cell, cardTable.cellLabel)}>
                  <div className={cardTable.value}>
                    <div className="flex items-center gap-2.5">
                      <Avatar name={appt.patient_name} size={32} />
                      <span className="font-semibold text-ink">{appt.patient_name || 'Patient'}</span>
                    </div>
                  </div>
                </td>
                <td role="cell" data-label="Therapist" className={cn('py-2.5 align-middle', cardTable.cell, cardTable.cellLabel)}>
                  <div className={cardTable.value}>
                    <div className="flex items-center gap-2 text-ink-2">
                      <Avatar name={appt.therapist_name} size={24} />
                      {appt.therapist_name || 'Unassigned'}
                    </div>
                  </div>
                </td>
                <td role="cell" data-label="Status" className={cn('py-2.5 align-middle', cardTable.cell, cardTable.cellLabel)}>
                  <div className={cardTable.value}>
                    <Badge tone={APPOINTMENT_TONE[appt.status] ?? 'neutral'}>{humanise(appt.status)}</Badge>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Card>
  );
}

function LeadsCard({ items }: { items: Lead[] }) {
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
      {rows.length === 0 ? (
        <p className="py-8 text-center text-sm text-muted">No leads yet.</p>
      ) : (
        <ul>
          {rows.map((lead) => (
            <li key={lead.id} className="flex items-center gap-3 border-b border-line-soft py-2.5 last:border-b-0">
              <Avatar name={lead.name} size={32} />
              <div className="min-w-0 flex-1">
                <p className="truncate font-semibold text-ink">{lead.name}</p>
                <p className="truncate text-xs text-muted">{lead.source ? humanise(lead.source) : 'Direct'}</p>
              </div>
              <Badge tone={LEAD_TONE[lead.stage] ?? 'neutral'}>{humanise(lead.stage)}</Badge>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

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

  const hasAnyDashboardView = canViewFinancials || canViewMyPerf || canViewAppts || canViewLeads || canViewPatients;

  // Admin / financial overview query
  const { data: overview, isLoading: isOverviewLoading, isError: isOverviewError, error: overviewError } =
    useAnalyticsOverview({ enabled: crmReady && canViewFinancials });
  const overviewData = overview?.data;

  // Therapist personal clinical performance query
  const { data: myPerf, isLoading: isPerfLoading, isError: isPerfError } =
    useMyPerformance('month', crmReady && canViewMyPerf && !canViewFinancials);

  // Operational queries
  // Server lists by India day (D-028): all of today (one day is small), the
  // next 7 from tomorrow, and the 7 most recent before today. Today is read
  // whole because its earlier visits are already past and would otherwise
  // fill a "from today" list. It used to load the 50 oldest appointments of
  // the clinic, so after 50 visits the card showed only old ones.
  const today = localToday();
  const { data: todayRes, isLoading: isTodayLoading } = useAppointmentList(
    { date: today, order: 'asc', offset: 0, limit: APPOINTMENTS_DAY_LIMIT },
    crmReady && canViewAppts,
  );
  const { data: upcomingRes, isLoading: isUpcomingLoading } = useAppointmentList(
    { start_date: addDays(today, 1), order: 'asc', offset: 0, limit: 7 },
    crmReady && canViewAppts,
  );
  const { data: recentRes, isLoading: isRecentLoading } = useAppointmentList(
    { end_date: addDays(today, -1), order: 'desc', offset: 0, limit: 7 },
    crmReady && canViewAppts,
  );
  // "Scheduled Appointments" KPI: scheduled visits from today on. It showed
  // the total of every appointment ever made, completed and cancelled too.
  const { data: scheduledRes, isLoading: isScheduledLoading } = useAppointmentList(
    { start_date: today, status: 'scheduled', offset: 0, limit: 1 },
    crmReady && canViewAppts,
  );
  const isApptsLoading = isTodayLoading || isUpcomingLoading || isRecentLoading || isScheduledLoading;
  const { data: leads, isLoading: isLeadsLoading } = useLeads(undefined, crmReady && canViewLeads);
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

  const appointments: Appointment[] = orderForDashboard([todayRes?.data ?? [], upcomingRes?.data ?? [], recentRes?.data ?? []]);
  const leadItems: Lead[] = (leads as Lead[] | undefined) ?? [];
  const showLists = !isLoading && hasAnyDashboardView && (canViewAppts || canViewLeads);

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
              Your account has no access areas switched on. Ask your admin.
            </p>
          </Card>
        ) : isLoading ? (
          <div className="flex h-64 items-center justify-center">
            <Loader2 className="h-8 w-8 animate-spin text-grove" />
          </div>
        ) : canViewFinancials ? (
          isOverviewError ? (
            <div role="alert" className="flex items-center gap-2 rounded-xl bg-danger-wash p-4 text-danger">
              <AlertCircle className="h-4 w-4" />
              Failed to load analytics: {(overviewError as any)?.message || 'Unknown error'}
            </div>
          ) : (
            /* Admin KPI Cards */
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
              <KpiCard
                hero
                label="Collected This Month"
                icon={IndianRupee}
                value={formatMoney(overviewData?.revenue.collected_amount_in_period)}
              />
              <KpiCard
                label="Total Patients"
                icon={Users}
                tone="teal"
                value={overviewData?.patients.total_patients ?? 0}
              />
              <KpiCard
                label="Today's Appointments"
                icon={Calendar}
                tone="info"
                value={overviewData?.appointments.today_appointments ?? 0}
              />
              <KpiCard
                label="Billed This Month"
                icon={Receipt}
                tone="grove"
                value={formatMoney(overviewData?.revenue.billed_amount_in_period)}
              />
              <KpiCard
                label="Outstanding (All Time)"
                icon={IndianRupee}
                tone="danger"
                value={formatMoney(overviewData?.revenue.outstanding_amount)}
              />
              <KpiCard
                label="Total Leads"
                icon={UserCheck}
                tone="warn"
                value={overviewData?.leads.total_leads ?? 0}
              />
            </div>
          )
        ) : canViewMyPerf ? (
          /* Personal Clinical KPI Cards */
          isPerfError ? (
            <div role="alert" className="flex items-center gap-2 rounded-xl bg-danger-wash p-4 text-danger">
              <AlertCircle className="h-4 w-4" />
              Failed to load your performance data.
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
              <KpiCard
                hero
                label="Today's Visits"
                icon={Calendar}
                value={myPerf?.data?.today_appointments ?? 0}
              />
              <KpiCard
                label="Completed This Month"
                icon={CheckCircle2}
                tone="grove"
                value={myPerf?.data?.completed_appointments_in_period ?? 0}
              />
              <KpiCard
                label="Treatment Sessions"
                icon={Stethoscope}
                tone="teal"
                value={myPerf?.data?.treatment_sessions_in_period ?? 0}
              />
              <KpiCard
                label="Patients Seen"
                icon={Users}
                tone="info"
                value={myPerf?.data?.patients_seen_in_period ?? 0}
              />
            </div>
          )
        ) : (
          /* Front Desk Operational KPI Cards */
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
            <KpiCard hero label="Total Patients" icon={Users} value={patientsRes?.meta?.total ?? 0} />
            <KpiCard
              label="Scheduled Appointments"
              icon={Calendar}
              tone="info"
              value={scheduledRes?.meta.total ?? 0}
            />
            <KpiCard label="Active Leads" icon={UserCheck} tone="warn" value={leads?.length ?? 0} />
            <KpiCard
              label="System Status"
              icon={TrendingUp}
              tone="grove"
              value={
                <span className="flex items-center gap-2 text-lg font-bold text-ok">
                  <span className="h-2.5 w-2.5 animate-pulse rounded-full bg-fresh" />
                  Operational
                </span>
              }
            />
          </div>
        )}

        {showLists && (
          <div
            className={
              canViewAppts && canViewLeads ? 'grid grid-cols-1 gap-4 xl:grid-cols-[1.85fr_1fr]' : 'grid grid-cols-1 gap-4'
            }
          >
            {canViewAppts && <AppointmentsCard items={appointments} />}
            {canViewLeads && <LeadsCard items={leadItems} />}
          </div>
        )}
      </div>
    </AppShell>
  );
}
