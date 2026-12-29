import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import DashboardPage from '../../app/(dashboard)/dashboard/page';
import { apiClient } from '../../lib/api-client';
import { useAuthStore } from '../../store';

vi.mock('../../components/layout/AppShell', () => ({
  AppShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}));
vi.mock('next/navigation', () => ({ useRouter: () => ({ replace: vi.fn() }) }));
vi.mock('../../lib/api-client', () => ({ apiClient: { get: vi.fn() } }));
// A tool counts only when this build knows its address.
vi.mock('../../lib/hub', async (original) => ({
  ...(await original<typeof import('../../lib/hub')>()),
  toolUrl: (key: string) => `http://tools.test/${key}`,
}));

const get = vi.mocked(apiClient.get);
let fail: RegExp | null = null;

const lead = (id: string, stage: string, converted_patient_id: string | null = null) => ({
  id, name: `Lead ${id}`, phone: '+919811111111', stage, converted_patient_id, source: null,
});
const LEADS = [lead('a', 'new'), lead('b', 'converted', 'p'), lead('c', 'lost'), lead('d', 'qualified'), lead('e', 'contacted', 'p')];
const OVERVIEW = {
  revenue: { collected_amount_in_period: '114559.00', billed_amount_in_period: '1021459.00', outstanding_amount: '906900.00' },
  patients: { total_patients: 76 },
  appointments: { today_appointments: 7 },
  leads: { total_leads: 85 },
};
const PERFORMANCE = {
  today_appointments: 2, completed_appointments_in_period: 3, treatment_sessions_in_period: 4, patients_seen_in_period: 5,
};

function show(capabilities: Record<string, string>, tools: string[] = []) {
  useAuthStore.setState({ capabilities, isAuthenticated: true, role: 'front_desk' });
  get.mockImplementation(async (url: string) => {
    if (fail?.test(url)) throw new Error('500');
    if (url === '/marketplace/installed') {
      return { data: { data: ['crm', ...tools].map((product_key) => ({ product_key, status: 'enabled', is_effective: true })) } } as never;
    }
    if (url === '/analytics/overview') return { data: { data: OVERVIEW } } as never;
    if (url === '/analytics/my-performance') return { data: { data: PERFORMANCE } } as never;
    if (url === '/patients') return { data: { data: [], meta: { total: 76 } } } as never;
    if (url === '/leads') return { data: { items: LEADS, total: LEADS.length } } as never;
    if (url === '/appointments') {
      return { data: { items: [{ id: 'v', scheduled_at: '2026-12-30T12:30:00Z', duration_minutes: 30, status: 'scheduled', patient_name: 'Asha Rao', therapist_name: 'Dr. Rao' }], total: 9 } } as never;
    }
    return { data: { data: [] } } as never;
  });
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
      <DashboardPage />
    </QueryClientProvider>,
  );
}
const tile = (label: string) => screen.getByText(label).closest('.rounded-2xl')!.querySelector('p')!.textContent;

beforeEach(() => {
  vi.clearAllMocks();
  fail = null;
});
afterEach(cleanup);

describe('Dashboard: only the boxes of the areas that are on (LIVE-D16)', () => {
  it('only Revenue: money, no patients, visits or leads', async () => {
    show({ 'analytics.clinic_financials': 'all' });
    expect(await screen.findByText('₹10,21,459.00')).toBeTruthy();
    for (const label of ['Total Patients', "Today's Appointments", 'Total Leads']) expect(screen.queryByText(label)).toBeNull();
  });

  it('admin: all six', async () => {
    show({ 'analytics.clinic_financials': 'all', 'patients.view': 'all', 'appointments.view': 'all', 'leads.view': 'all' });
    await screen.findByText('₹10,21,459.00');
    expect([tile('Total Patients'), tile("Today's Appointments"), tile('Total Leads')]).toEqual(['76', '7', '85']);
  });

  it('front desk with only Leads: only the leads, without converted and lost ones (LIVE-D22)', async () => {
    show({ 'leads.view': 'all' });
    await screen.findByText('Active Leads');
    expect(tile('Active Leads')).toBe('2');
    for (const label of ['Total Patients', 'Scheduled Appointments', 'System Status']) expect(screen.queryByText(label)).toBeNull();
  });

  it('therapist without Appointments: only the own numbers of the areas that are on', async () => {
    show({ 'analytics.my_performance': 'own', 'treatments.view': 'all' });
    await screen.findByText('Treatment Sessions');
    expect(tile('Treatment Sessions')).toBe('4');
    for (const label of ["Today's Visits", 'Completed This Month', 'Patients Seen']) expect(screen.queryByText(label)).toBeNull();
  });
});

describe('Dashboard: nothing to show (LIVE-D21)', () => {
  const NONE = /no access areas switched on/;
  const OTHER = /no numbers for you on this page/;
  it('says "no access areas" only when that is true', async () => {
    show({ 'patients.view': 'none' });
    expect(await screen.findByText(NONE)).toBeTruthy();
  });
  it.each([
    ['only Billing', { 'invoices.view': 'all' }, []],
    ['only a tool', { 'exercises.view': 'all' }, ['exercise-library']],
  ] as [string, Record<string, string>, string[]][])('%s: other words', async (_name, capabilities, tools) => {
    show(capabilities, tools);
    expect(await screen.findByText(OTHER)).toBeTruthy();
    expect(screen.queryByText(NONE)).toBeNull();
  });
});

describe('Dashboard: a load error is not a 0 and not an empty list (BT-B9)', () => {
  const FRONT_DESK = { 'patients.view': 'all', 'appointments.view': 'all', 'leads.view': 'all' };
  it('visits: says so and tries again', async () => {
    fail = /appointments/;
    show(FRONT_DESK);
    expect(await screen.findByText('Could not load appointments.')).toBeTruthy();
    expect(screen.queryByText('No appointments yet.')).toBeNull();
    expect([tile('Scheduled Appointments'), tile('Total Patients')]).toEqual(['–', '76']);
    fail = null;
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('Asha Rao')).toBeTruthy();
  });
  it('leads and patients: a dash', async () => {
    fail = /leads|patients/;
    show(FRONT_DESK);
    expect(await screen.findByText('Could not load leads.')).toBeTruthy();
    expect([tile('Active Leads'), tile('Total Patients')]).toEqual(['–', '–']);
  });
  it('money: one message, the lists stay', async () => {
    fail = /overview/;
    show({ ...FRONT_DESK, 'analytics.clinic_financials': 'all' });
    expect(await screen.findByText('Could not load your numbers.')).toBeTruthy();
    expect(screen.queryByText(/₹/)).toBeNull();
    await waitFor(() => expect(screen.getByText('Asha Rao')).toBeTruthy());
  });
});

it('shows the time of a visit as 06:00 PM, India time (LIVE-E6)', async () => {
  show({ 'appointments.view': 'all' });
  expect(await screen.findByText('06:00 PM')).toBeTruthy();
});
