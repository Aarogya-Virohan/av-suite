import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AddAppointmentSlideOver } from '../../appointments/components/AddAppointmentSlideOver';
import { CreateInvoiceSlideOver } from '../../billing/components/CreateInvoiceSlideOver';
import { useAuthStore } from '../../../store';
import { PATIENTS, searchPatients, tag } from './fakePatientServer';

type Config = { params?: Record<string, unknown>; signal?: AbortSignal };
const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock('next/navigation', () => ({ useRouter: () => ({ replace: vi.fn(), push: vi.fn() }), usePathname: () => '/x' }));
vi.mock('../../../lib/api-client', () => ({ apiClient: api }));

let patients = PATIENTS;
/** Replaced by a test that needs a slow or failing answer. */
let answer: (config: Config) => Promise<unknown>;
const patientCalls = () => api.get.mock.calls.filter(([url]) => url === '/patients');

beforeEach(() => {
  patients = PATIENTS;
  answer = async (config) => searchPatients(patients, config.params);
  api.get.mockReset().mockImplementation(async (url: string, config: Config = {}) => {
    if (url === '/patients') return answer(config);
    if (url === '/appointments/therapists') return { data: [{ id: 't1', name: 'Dr. T', role: 'therapist' }] };
    if (url === '/appointments') return { data: { data: [], meta: { total: 0 } } };
    return { data: [] };
  });
  api.post.mockReset().mockResolvedValue({ data: {} });
  useAuthStore.setState({
    isAuthenticated: true,
    clinic: { id: 'c', name: 'Asha Spine Care', code: 'ASC', branding_logo_url: null, branding_color: null },
    capabilities: { 'patients.view': 'all', 'appointments.create': 'all', 'invoices.create': 'all' },
  });
});
afterEach(cleanup);

const onClose = vi.fn();
const wrap = (node: React.ReactNode) => {
  onClose.mockReset();
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);
};
const appointment = () => wrap(<AddAppointmentSlideOver isOpen onClose={onClose} />);
const invoice = () => wrap(<CreateInvoiceSlideOver isOpen onClose={onClose} />);

const field = () => screen.getByRole('button', { name: /^Patient \*/ });
const box = () => screen.getByRole('combobox', { name: 'Patient *' });
const listOpen = () => screen.queryByRole('combobox', { name: 'Patient *' }) !== null;
const rows = () => within(screen.getByRole('listbox')).queryAllByRole('option');
const status = (text: string) => screen.findByText(text, {}, { timeout: 2000 });
const type = (text: string) => fireEvent.change(box(), { target: { value: text } });
const press = (key: string) => fireEvent.keyDown(box(), { key });
const open = async () => {
  fireEvent.click(field());
  await waitFor(() => expect(rows()).toHaveLength(20), { timeout: 2000 });
};
const only = (name: string) =>
  waitFor(
    () => {
      expect(rows()).toHaveLength(1);
      expect(rows()[0].textContent).toContain(name);
      expect(rows()[0].getAttribute('aria-disabled')).toBe('false');
    },
    { timeout: 2000 },
  );

const FORMS = [
  {
    name: 'Book Appointment',
    render: appointment,
    url: '/appointments',
    save: async () => {
      await screen.findByRole('option', { name: /Dr\. T/ });
      fireEvent.click(screen.getByRole('button', { name: 'Book Appointment' }));
    },
  },
  {
    name: 'Create Invoice',
    render: invoice,
    url: '/invoices',
    save: async () => {
      fireEvent.change(screen.getByRole('textbox', { name: 'Item 1 description' }), { target: { value: 'Visit' } });
      fireEvent.change(screen.getByRole('spinbutton', { name: 'Item 1 unit price' }), { target: { value: '500' } });
      fireEvent.click(screen.getByRole('button', { name: 'Generate Invoice' }));
    },
  },
];

describe.each(FORMS)('$name: patient search', (form) => {
  it.each(['Oldest Zaveri', '9812300001', '+91 98123 00001', 'ASC-000001', ' asc  1 '])(
    'finds the oldest of 103 by "%s" and saves that patient',
    async (text) => {
      form.render();
      await open();
      expect(rows().some((r) => r.textContent?.includes('Zaveri'))).toBe(false);
      type(text);
      await only('Oldest Zaveri');
      press('Enter');
      expect(field().textContent).toContain('Oldest Zaveri');
      expect(field().textContent).toContain('ASC-000001');
      expect(document.activeElement).toBe(field());
      await form.save();
      await waitFor(() => expect(api.post).toHaveBeenCalled());
      expect(api.post.mock.calls[0][0]).toBe(form.url);
      expect(api.post.mock.calls[0][1].patient_id).toBe('p1');
    },
  );

  it('shows the error and focuses the closed field when no patient is chosen', async () => {
    form.render();
    fireEvent.click(screen.getByRole('button', { name: form.name === 'Book Appointment' ? 'Book Appointment' : 'Generate Invoice' }));
    await screen.findByText('Patient selection is required');
    await waitFor(() => expect(document.activeElement).toBe(field()));
    expect(listOpen()).toBe(false);
    expect(api.post).not.toHaveBeenCalled();
    expect(patientCalls()).toHaveLength(0);
  });

  it('Enter in the box never submits; the first Escape closes only the list', async () => {
    form.render();
    await open();
    expect(press('Enter')).toBe(false); // default prevented
    expect(screen.queryByText('Patient selection is required')).toBeNull();
    press('Escape');
    expect(listOpen()).toBe(false);
    expect(onClose).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(field());
    fireEvent.keyDown(field(), { key: 'Escape' });
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});

describe('choosing', () => {
  it('asks for the newest 20 without search, and says how many there are', async () => {
    appointment();
    expect(patientCalls()).toHaveLength(0);
    await open();
    expect(patientCalls()[0][1].params).toEqual({ search: undefined, page: 1, page_size: 20, sort: 'created', order: 'desc' });
    await status('Showing 20 of 103. Type to find others.');
  });

  it('nobody on open + Enter, nor with many matches', async () => {
    appointment();
    await open();
    press('Enter');
    expect(listOpen()).toBe(true);
    type('Asha Rao');
    await waitFor(() => expect(rows()).toHaveLength(2), { timeout: 2000 });
    await waitFor(() => expect(rows()[0].getAttribute('aria-disabled')).toBe('false'));
    press('Enter');
    expect(listOpen()).toBe(true);
    // Two of the same name are told apart by phone and Patient ID.
    expect(rows()[0].textContent).toContain('+91 98123 00003 · ASC-000003');
    expect(rows()[1].textContent).toContain('+91 98123 00002 · ASC-000002');
  });

  it('arrows mark a row (the first press the first), and hovering does not', async () => {
    appointment();
    await open();
    fireEvent.mouseEnter(rows()[3]);
    fireEvent.mouseOver(rows()[3]);
    press('Enter');
    expect(listOpen()).toBe(true);
    press('ArrowUp');
    expect(rows()[0].getAttribute('aria-selected')).toBe('true');
    press('ArrowDown');
    expect(rows()[1].getAttribute('aria-selected')).toBe('true');
    expect(box().getAttribute('aria-activedescendant')).toBe(rows()[1].id);
    press('Enter');
    expect(field().textContent).toContain(`Patient ${tag(102)}`);
  });

  it('changing the text removes the mark', async () => {
    appointment();
    await open();
    press('ArrowDown');
    type('Asha');
    type('');
    await waitFor(() => expect(rows()[0].getAttribute('aria-disabled')).toBe('false'));
    expect(rows().every((r) => r.getAttribute('aria-selected') === 'false')).toBe(true);
    press('Enter');
    expect(listOpen()).toBe(true);
  });

  it('old rows choose nobody while the answer is slow, and a late older answer never replaces a newer one', async () => {
    const held: { term: unknown; signal?: AbortSignal; release: () => void }[] = [];
    appointment();
    await open();
    answer = (config) =>
      new Promise((resolve) =>
        held.push({ term: config.params?.search, signal: config.signal, release: () => resolve(searchPatients(patients, config.params)) }),
      );
    press('ArrowDown');
    type('Asha');
    press('Enter');
    fireEvent.click(rows()[0]);
    expect(listOpen()).toBe(true);
    await waitFor(() => expect(held).toHaveLength(1), { timeout: 2000 });
    press('Enter');
    fireEvent.click(rows()[0]);
    expect(listOpen()).toBe(true);
    await status('Searching…');

    type('Oldest');
    await waitFor(() => expect(held).toHaveLength(2), { timeout: 2000 });
    expect(held[0].signal?.aborted).toBe(true);
    await act(async () => held[1].release());
    await only('Oldest Zaveri');
    await act(async () => held[0].release());
    await only('Oldest Zaveri');
  });

  it('a click chooses; the name stays when a later search does not list the patient', async () => {
    appointment();
    await open();
    fireEvent.click(rows()[0]);
    expect(field().textContent).toContain(`Patient ${tag(103)}`);
    fireEvent.click(field());
    type('Oldest');
    await only('Oldest Zaveri');
    press('Escape');
    expect(field().textContent).toContain(`Patient ${tag(103)}`);
  });

  it('keeps the text when the window loses focus; a click outside or leaving the field closes', async () => {
    appointment();
    await open();
    type('Ash');
    fireEvent.blur(box(), { relatedTarget: null });
    fireEvent.blur(window);
    expect((box() as HTMLInputElement).value).toBe('Ash');
    fireEvent.mouseDown(screen.getByRole('heading', { name: 'Book Appointment' }));
    expect(listOpen()).toBe(false);
    fireEvent.click(field());
    press('Tab');
    expect(listOpen()).toBe(false);
    fireEvent.click(field());
    act(() => screen.getByLabelText('Date & Time *').focus());
    expect(listOpen()).toBe(false);
  });

  it('a patient added a moment ago shows when the list is opened again', async () => {
    appointment();
    await open();
    press('Escape');
    patients = [...PATIENTS, { ...PATIENTS[0], id: 'p104', first_name: 'Fresh', display_number: 104, created_at: '2026-12-01T00:00:00.000Z' }];
    fireEvent.click(field());
    await waitFor(() => expect(rows()[0]?.textContent).toContain('Fresh'), { timeout: 2000 });
  });
});

describe('messages', () => {
  it('no match, with the phone hint for 3 to 6 digits only', async () => {
    appointment();
    await open();
    type('nobody');
    await status('No patient found.');
    type('98765');
    await status('No patient found. For a phone number, type at least 7 digits.');
  });

  it('a patient without last name or phone leaves no gap', async () => {
    appointment();
    await open();
    type('Mononym');
    await only('Mononym');
    expect(rows()[0].textContent).toBe('MononymASC-000004');
  });

  it('a clinic without patients', async () => {
    patients = [];
    appointment();
    fireEvent.click(field());
    await status('No patients yet.');
  });

  it('a failure shows no raw error and can be tried again', async () => {
    answer = async () => Promise.reject(new Error('ECONNREFUSED 500'));
    appointment();
    fireEvent.click(field());
    await status('Could not load patients.');
    expect(screen.queryByText(/ECONNREFUSED/)).toBeNull();
    answer = async (config) => searchPatients(patients, config.params);
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(document.activeElement).toBe(box());
    await waitFor(() => expect(rows()).toHaveLength(20), { timeout: 2000 });
  });

  it('without the right to view patients: a message and no request', async () => {
    useAuthStore.setState({ capabilities: { 'appointments.create': 'all' } });
    appointment();
    fireEvent.click(field());
    await status('You do not have access to patients. Ask your admin.');
    type('Asha');
    await new Promise((r) => setTimeout(r, 400));
    expect(patientCalls()).toHaveLength(0);
  });
});
