import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useAuthStore } from '../../store';
import type { Appointment } from '../../types/api';
import { AddAppointmentSlideOver } from './components/AddAppointmentSlideOver';
import { RescheduleSlideOver } from './components/RescheduleSlideOver';
import { RequestReviewSlideOver } from './components/RequestReviewSlideOver';
import { clashLines, pastLines } from './visitCheck';

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), patch: vi.fn() }));
const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn(), info: vi.fn() }));
vi.mock('../../lib/api-client', () => ({ apiClient: api, apiErrorCode: vi.fn(), API_BASE_URL: '' }));
vi.mock('sonner', () => ({ toast }));
vi.mock('../patients/components/PatientSearchField', () => ({
  PatientSearchField: ({ onChange }: { onChange: (id: string) => void }) => (
    <button type="button" onClick={() => onChange('p1')}>
      pick patient
    </button>
  ),
}));

const visit = (over: Partial<Appointment> = {}): Appointment =>
  ({
    id: 'v1', patient_id: 'p1', therapist_id: 't1', patient_name: 'Asha Verma', therapist_name: 'Arjun Malhotra',
    scheduled_at: '2099-01-05T12:30:00Z', duration_minutes: 45, status: 'scheduled', source: 'manual', ...over,
  }) as Appointment;

const original = useAuthStore.getState();
let existing: Appointment[];
let list: () => Promise<unknown>;
const request = {
  id: 'r1', name: 'Ravi K', phone: '+919876501234', age: 34, status: 'pending', created_at: '2026-12-08T05:00:00Z',
  preferred_date: '2099-01-05', preferred_time: '18:15:00', documents: [], matches: [],
};

beforeEach(() => {
  existing = [visit()];
  list = async () => ({ data: { items: existing, total: existing.length } });
  api.get.mockImplementation(async (url: string) => {
    if (url === '/appointments/therapists')
      return { data: [{ id: 't1', name: 'Arjun Malhotra', role: 'therapist' }, { id: 't2', name: 'Neha Kapoor', role: 'admin' }] };
    if (url === '/appointments') return list();
    if (url === '/appointment-requests/r1') return { data: { data: request } };
    return { data: [] };
  });
  api.post.mockResolvedValue({ data: { data: {} } });
  api.patch.mockResolvedValue({ data: {} });
  useAuthStore.setState({
    role: 'front_desk' as never,
    capabilities: {
      'appointments.view': 'all', 'appointments.create': 'all', 'appointments.edit': 'all',
      'booking.view': 'all', 'booking.approve': 'all', 'patients.view': 'all',
    } as never,
  });
});
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
  useAuthStore.setState({ role: original.role, capabilities: original.capabilities });
});

const onClose = vi.fn();
const wrap = (node: React.ReactNode) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);
const button = (name: string | RegExp) => screen.getByRole('button', { name });
const set = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const CLASH = 'Arjun Malhotra already has a visit with Asha Verma on 5 Jan 2099, 06:00 PM to 06:45 PM.';

const openBooking = async (time: string) => {
  wrap(<AddAppointmentSlideOver isOpen onClose={onClose} />);
  await screen.findByRole('option', { name: /Arjun/ });
  fireEvent.click(button('pick patient'));
  set('Therapist / Provider *', 't1');
  set('Date & Time *', time);
};
const openReschedule = (over: Partial<Appointment> = {}) =>
  wrap(<RescheduleSlideOver isOpen onClose={onClose} appointment={visit({ id: 'v2', scheduled_at: '2099-01-05T05:30:00Z', duration_minutes: 30, ...over })} />);
const openRequest = async () => {
  wrap(<RequestReviewSlideOver request={request as never} onClose={onClose} onChanged={vi.fn()} />);
  fireEvent.click(await screen.findByText('New patient'));
  await screen.findByRole('option', { name: /Arjun/ });
  set('Therapist (needed to book)', 't1');
};

describe('another visit at the same time (LIVE-B5)', () => {
  it('Book Visit names the other visit and books only after "Book anyway"', async () => {
    await openBooking('2099-01-05T18:15');
    fireEvent.click(button('Book Appointment'));
    const ask = await screen.findByRole('alertdialog');
    expect(ask.textContent).toContain(CLASH);
    expect(document.activeElement).toBe(button('Go back'));
    expect(api.post).not.toHaveBeenCalled();
    fireEvent.click(button('Book anyway'));
    await waitFor(() => expect(api.post).toHaveBeenCalledTimes(1));
    expect(api.post.mock.calls[0][1]).toMatchObject({ patient_id: 'p1', therapist_id: 't1', scheduled_at: '2099-01-05T12:45:00.000Z' });
  });

  it('withdraws the question when the time changes, and books a free time at once', async () => {
    await openBooking('2099-01-05T18:15');
    fireEvent.click(button('Book Appointment'));
    await screen.findByRole('alertdialog');
    set('Date & Time *', '2099-01-05T18:45');
    expect(screen.queryByRole('alertdialog')).toBeNull();
    fireEvent.click(button('Book Appointment'));
    await waitFor(() => expect(api.post).toHaveBeenCalledTimes(1));
  });

  it('does not count a cancelled visit', async () => {
    existing = [visit({ status: 'cancelled' as never })];
    await openBooking('2099-01-05T18:15');
    fireEvent.click(button('Book Appointment'));
    await waitFor(() => expect(api.post).toHaveBeenCalledTimes(1));
  });

  it('asks when the check fails, and can still book', async () => {
    list = async () => Promise.reject(new Error('offline'));
    await openBooking('2099-01-05T18:15');
    fireEvent.click(button('Book Appointment'));
    expect((await screen.findByRole('alertdialog')).textContent).toContain("Could not check this therapist's other visits");
    expect(api.get.mock.calls.some(([url, config]) => url === '/appointments' && config.timeout === 8000)).toBe(true);
    fireEvent.click(button('Book anyway'));
    await waitFor(() => expect(api.post).toHaveBeenCalledTimes(1));
  });

  it('sees a visit that a colleague booked after the form was opened', async () => {
    existing = [];
    await openBooking('2099-01-05T18:15');
    await waitFor(() => expect(api.get.mock.calls.some(([url]) => url === '/appointments')).toBe(true));
    existing = [visit()];
    fireEvent.click(button('Book Appointment'));
    expect((await screen.findByRole('alertdialog')).textContent).toContain(CLASH);
  });

  it('books nothing when the drawer is closed during the check', async () => {
    let release = () => {};
    const view = await (async () => {
      const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      const node = (isOpen: boolean) => (
        <QueryClientProvider client={client}>
          <AddAppointmentSlideOver isOpen={isOpen} onClose={onClose} />
        </QueryClientProvider>
      );
      const r = render(node(true));
      return { close: () => r.rerender(node(false)) };
    })();
    await screen.findByRole('option', { name: /Arjun/ });
    fireEvent.click(button('pick patient'));
    set('Therapist / Provider *', 't1');
    set('Date & Time *', '2099-01-07T10:00');
    list = () => new Promise((resolve) => (release = () => resolve({ data: { items: [] } })));
    const before = api.get.mock.calls.length;
    fireEvent.click(button('Book Appointment'));
    await waitFor(() => expect(api.get.mock.calls.length).toBeGreaterThan(before));
    view.close();
    await act(async () => release());
    expect(api.post).not.toHaveBeenCalled();
  });

  it('Reschedule asks too, and a visit does not clash with itself', async () => {
    existing = [visit(), visit({ id: 'v2', scheduled_at: '2099-01-05T05:30:00Z', duration_minutes: 30 })];
    openReschedule();
    set('New Date & Time *', '2099-01-05T11:15');
    fireEvent.click(button('Confirm Reschedule'));
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/appointments/v2', { scheduled_at: '2099-01-05T05:45:00.000Z' }));
    cleanup();
    api.patch.mockClear();
    openReschedule();
    set('New Date & Time *', '2099-01-05T18:00');
    fireEvent.click(button('Confirm Reschedule'));
    expect((await screen.findByRole('alertdialog')).textContent).toContain(CLASH);
    expect(api.patch).not.toHaveBeenCalled();
    fireEvent.click(button('Book anyway'));
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/appointments/v2', { scheduled_at: '2099-01-05T12:30:00.000Z' }));
  });

  it('Reschedule without a change sends nothing', async () => {
    openReschedule();
    fireEvent.click(button('Confirm Reschedule'));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(api.patch).not.toHaveBeenCalled();
  });

  it('a booking request asks too', async () => {
    await openRequest();
    fireEvent.click(button('Add patient and book'));
    expect((await screen.findByRole('alertdialog')).textContent).toContain(CLASH);
    expect(api.post).not.toHaveBeenCalled();
    fireEvent.click(button('Book anyway'));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/appointment-requests/r1/approve', expect.objectContaining({ therapist_id: 't1', start_time: '18:15' })));
  });

  it('names at most three visits', () => {
    expect(clashLines([1, 2, 3, 4, 5].map((n) => visit({ id: `${n}` })))).toHaveLength(4);
    expect(clashLines([1, 2, 3, 4, 5].map((n) => visit({ id: `${n}` })))[3]).toBe('And 2 more visits at this time.');
  });
});

describe('a visit in the past (LIVE-B7, BT-D9)', () => {
  it('Book Visit asks and then saves', async () => {
    await openBooking('2018-01-14T10:00');
    expect(screen.getByText(/This is in the past: 14 Jan 2018, 10:00 AM/)).toBeTruthy();
    fireEvent.click(button('Book Appointment'));
    expect((await screen.findByRole('alertdialog')).textContent).toContain('This is in the past: 14 Jan 2018, 10:00 AM.');
    expect(api.post).not.toHaveBeenCalled();
    fireEvent.click(button('Save anyway'));
    await waitFor(() => expect(api.post).toHaveBeenCalledTimes(1));
  });

  it('Reschedule asks, and "Go back" keeps what was typed', async () => {
    openReschedule();
    set('New Date & Time *', '2020-01-01T10:00');
    fireEvent.click(button('Confirm Reschedule'));
    await screen.findByRole('alertdialog');
    fireEvent.click(button('Go back'));
    expect(api.patch).not.toHaveBeenCalled();
    expect((screen.getByLabelText('New Date & Time *') as HTMLInputElement).value).toBe('2020-01-01T10:00');
  });

  it('changing only the length of a past visit asks nothing', async () => {
    openReschedule({ scheduled_at: '2020-01-01T04:30:00Z' });
    set('Duration (Minutes) *', '45');
    fireEvent.click(button('Confirm Reschedule'));
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/appointments/v2', { duration_minutes: 45 }));
  });

  it('a booking request asks too', async () => {
    await openRequest();
    set('Date', '2020-01-01');
    fireEvent.click(button('Add patient and book'));
    expect((await screen.findByRole('alertdialog')).textContent).toContain('This is in the past: 1 Jan 2020');
    expect(api.post).not.toHaveBeenCalled();
  });

  it('counts days in India: earlier today is not the past', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-12-30T12:00:00Z'));
    expect(pastLines('2026-12-29T18:30:00Z')).toEqual([]); // 00:00 today in India
    expect(pastLines('2026-12-29T18:29:00Z')).toHaveLength(1);
    expect(pastLines('not a date')).toEqual([]);
    vi.useRealTimers();
  });
});

describe('Reschedule can change the therapist (LIVE-D5)', () => {
  it('sends only the new therapist, and checks that one for another visit', async () => {
    existing = [visit({ id: 'v9', therapist_id: 't2', therapist_name: 'Neha Kapoor', scheduled_at: '2099-01-05T05:30:00Z' })];
    openReschedule();
    await screen.findByRole('option', { name: 'Neha Kapoor' });
    expect((screen.getByLabelText('Therapist') as HTMLSelectElement).value).toBe('t1');
    set('Therapist', 't2');
    fireEvent.click(button('Confirm Reschedule'));
    expect((await screen.findByRole('alertdialog')).textContent).toContain('Neha Kapoor already has a visit');
    expect(api.get.mock.calls.filter(([url]) => url === '/appointments').at(-1)?.[1].params.therapist).toBe('t2');
    fireEvent.click(button('Book anyway'));
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/appointments/v2', { therapist_id: 't2' }));
  });

  it('keeps a therapist who is no longer in the list', async () => {
    openReschedule({ therapist_id: 'gone', therapist_name: 'Old Colleague' });
    await screen.findByRole('option', { name: 'Neha Kapoor' });
    expect((screen.getByLabelText('Therapist') as HTMLSelectElement).value).toBe('gone');
    set('New Date & Time *', '2099-01-06T10:00');
    fireEvent.click(button('Confirm Reschedule'));
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/appointments/v2', { scheduled_at: '2099-01-06T04:30:00.000Z' }));
  });

  it('is not offered to someone with own visits only', () => {
    useAuthStore.setState({ capabilities: { 'appointments.view': 'own', 'appointments.create': 'own', 'appointments.edit': 'own' } as never });
    openReschedule();
    expect(screen.queryByLabelText('Therapist')).toBeNull();
  });
});

describe('visit length (BT-D7)', () => {
  it.each([
    ['481', 'Maximum 480 minutes (8 hours)'],
    ['5000000000', 'Maximum 480 minutes (8 hours)'],
    ['10', 'Minimum 15 minutes'],
    ['', 'Enter the length in minutes'],
    ['30.5', 'Use whole minutes'],
  ])('%s is refused in both forms', async (typed, message) => {
    await openBooking('2099-01-07T10:00');
    set('Duration (mins)', typed);
    fireEvent.click(button('Book Appointment'));
    expect(await screen.findByText(message)).toBeTruthy();
    cleanup();
    openReschedule();
    set('Duration (Minutes) *', typed);
    fireEvent.click(button('Confirm Reschedule'));
    expect(await screen.findByText(message)).toBeTruthy();
    expect(api.post).not.toHaveBeenCalled();
    expect(api.patch).not.toHaveBeenCalled();
  });

  it('an old visit with another length can still be moved', async () => {
    openReschedule({ duration_minutes: 600 });
    set('New Date & Time *', '2099-02-01T10:00');
    fireEvent.click(button('Confirm Reschedule'));
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/appointments/v2', { scheduled_at: '2099-02-01T04:30:00.000Z' }));
  });

  it('shows the reason the server gives and keeps the form', async () => {
    api.patch.mockRejectedValue(new Error('This visit could not be found.'));
    openReschedule();
    set('New Date & Time *', '2099-02-01T10:00');
    fireEvent.click(button('Confirm Reschedule'));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('This visit could not be found.'));
    expect(onClose).not.toHaveBeenCalled();
  });
});
