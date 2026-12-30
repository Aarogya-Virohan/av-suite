import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useAuthStore } from '../../store';
import type { Appointment } from '../../types/api';
import AppointmentsPage from '../../app/(dashboard)/appointments/page';

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), patch: vi.fn() }));
vi.mock('../../lib/api-client', () => ({ apiClient: api, apiErrorCode: vi.fn(), API_BASE_URL: '' }));
vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));
vi.mock('../../components/layout/AppShell', () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock('./components/BookingLinkCard', () => ({ BookingLinkCard: () => null }));
vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => '/appointments',
  useSearchParams: () => new URLSearchParams('date=2099-01-05'),
}));

const visit = (id: string, over: Partial<Appointment> = {}): Appointment =>
  ({
    id, patient_id: `p-${id}`, therapist_id: 't1', patient_name: `Patient ${id}`, therapist_name: 'Arjun Malhotra',
    scheduled_at: '2099-01-05T12:30:00Z', duration_minutes: 45, status: 'scheduled', source: 'manual', ...over,
  }) as Appointment;

const FORMS = Array.from({ length: 130 }, (_, i) => ({
  id: `r${i}`, name: `Form ${i}`, phone: '+919876501234', created_at: '2026-12-08T05:00:00Z',
  status: i < 120 ? 'pending' : i < 126 ? 'approved' : 'rejected', preferred_language: 'en',
}));
let forms = FORMS;
let visits: () => Promise<unknown>;
let requests: (params: { status?: string; offset: number; limit: number }) => Promise<unknown>;
const original = useAuthStore.getState();
const ALL = {
  'appointments.view': 'all', 'appointments.create': 'all', 'appointments.edit': 'all',
  'booking.view': 'all', 'booking.approve': 'all', 'patients.view': 'all',
};

beforeEach(() => {
  forms = FORMS;
  visits = async () => ({
    data: { items: [visit('a'), visit('b', { status: 'cancelled' as never }), visit('c', { status: 'completed' as never })], total: 3, cancelled_total: 1 },
  });
  requests = async ({ status, offset, limit }) => {
    const rows = forms.filter((f) => !status || f.status === status);
    return { data: { data: rows.slice(offset, offset + limit), meta: { total: rows.length, offset, limit } } };
  };
  api.get.mockImplementation(async (url: string, config?: { params: never }) => {
    if (url === '/appointments') return visits();
    if (url === '/appointment-requests') return requests(config!.params);
    return { data: [] };
  });
  api.patch.mockResolvedValue({ data: {} });
  useAuthStore.setState({ role: 'front_desk' as never, capabilities: ALL as never });
});
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
  useAuthStore.setState({ role: original.role, capabilities: original.capabilities });
});

const show = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AppointmentsPage />
    </QueryClientProvider>,
  );
const openRequests = async () => {
  show();
  fireEvent.click(await screen.findByRole('button', { name: /Pending Requests/ }));
};
const names = () => screen.queryAllByRole('button', { name: /the form of Form/ }).map((b) => b.getAttribute('aria-label')!.replace(/^.*Form /, ''));

describe('booking requests (BT-B12, S-pending)', () => {
  it('counts every waiting form and reaches the oldest one', async () => {
    await openRequests();
    await waitFor(() => expect(names()).toHaveLength(100));
    expect(screen.getByRole('button', { name: /Pending Requests/ }).textContent).toContain('120');
    fireEvent.click(screen.getByRole('button', { name: 'Next page' }));
    await waitFor(() => expect(names()).toEqual(Array.from({ length: 20 }, (_, i) => String(100 + i))));
  });

  it('lists only new forms until another status is picked', async () => {
    forms = FORMS.slice(115);
    await openRequests();
    await waitFor(() => expect(names()).toHaveLength(5));
    expect(screen.queryByRole('button', { name: /^View the form/ })).toBeNull();
    fireEvent.change(screen.getByLabelText('Forms'), { target: { value: 'rejected' } });
    await waitFor(() => expect(names()).toEqual(['126', '127', '128', '129']));
    fireEvent.change(screen.getByLabelText('Forms'), { target: { value: '' } });
    await waitFor(() => expect(names()).toHaveLength(15));
  });

  it('goes back a page when the last form of the last page is gone', async () => {
    forms = FORMS.slice(0, 101);
    await openRequests();
    await waitFor(() => expect(names()).toHaveLength(100));
    forms = FORMS.slice(0, 100);
    fireEvent.click(screen.getByRole('button', { name: 'Next page' }));
    await waitFor(() => expect(names()).toHaveLength(100));
  });

  it('says that loading failed, never that there are no forms', async () => {
    const works = requests;
    requests = async () => Promise.reject(new Error('down'));
    await openRequests();
    expect(await screen.findByText('Could not load patient forms.')).toBeTruthy();
    expect(screen.queryByText(/No .*patient forms/)).toBeNull();
    requests = works;
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    await waitFor(() => expect(names()).toHaveLength(100));
  });
});

describe('list of visits', () => {
  const row = (name: string) => screen.getByText(name).closest('[data-testid="visit"]') as HTMLElement;

  it('says that loading failed and tries again', async () => {
    const works = visits;
    visits = async () => Promise.reject(new Error('down'));
    show();
    expect(await screen.findByText('Could not load appointments.')).toBeTruthy();
    visits = works;
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('Patient a')).toBeTruthy();
  });

  it('counts cancelled visits apart (LIVE-D3)', async () => {
    show();
    await screen.findByText('Patient a');
    expect(screen.getByTestId('appointments-count').textContent).toBe('2 appointments, 1 cancelled');
  });

  it('offers Reschedule only on an open visit (S-reschedule-closed)', async () => {
    show();
    await screen.findByText('Patient a');
    expect(within(row('Patient a')).queryByRole('button', { name: 'Reschedule' })).toBeTruthy();
    expect(within(row('Patient b')).queryByRole('button', { name: 'Reschedule' })).toBeNull();
    expect(within(row('Patient c')).queryByRole('button', { name: 'Reschedule' })).toBeNull();
  });

  it('links the name to the patient, only with Patients access (LIVE-D4)', async () => {
    show();
    const link = await screen.findByRole('link', { name: 'Patient a' });
    expect(link.getAttribute('href')).toBe('/patients/p-a');
    cleanup();
    useAuthStore.setState({ capabilities: { ...ALL, 'patients.view': 'none' } as never });
    show();
    await screen.findByText('Patient a');
    expect(screen.queryByRole('link', { name: 'Patient a' })).toBeNull();
  });

  it('shows 06:00 PM and keeps the order of the server (LIVE-E6)', async () => {
    visits = async () => ({
      data: { items: [visit('m', { scheduled_at: '2099-01-05T03:30:00Z' }), visit('n', { scheduled_at: '2099-01-05T06:30:00Z' }), visit('e')], total: 3 },
    });
    show();
    await screen.findByText('Patient m');
    expect(screen.getAllByTestId('visit').map((r) => r.textContent!.match(/\d\d:\d\d [AP]M/)![0])).toEqual(['09:00 AM', '12:00 PM', '06:00 PM']);
  });
});
