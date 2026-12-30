import React from 'react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { apiClient } from '../../../../lib/api-client';
import { useAuthStore } from '../../../../store';
import PatientWorkspacePage from './page';

vi.mock('../../../../lib/api-client', () => ({ apiClient: { get: vi.fn(), post: vi.fn() }, apiErrorCode: vi.fn(), API_BASE_URL: '' }));
vi.mock('next/navigation', () => ({ useParams: () => ({ id: 'p1' }), useRouter: () => ({ push: vi.fn() }) }));
vi.mock('../../../../components/layout/AppShell', () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock('../../../../features/screening/PriorityContacts', () => ({ PriorityContactStrip: () => null }));
vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

const get = vi.mocked(apiClient.get);
const patient = { id: 'p1', first_name: 'Asha', last_name: 'Rao', phone: '+919811111111', age: 41, date_of_birth: null, display_number: 3, created_at: '2026-12-01T05:00:00Z' };
const list = (...items: unknown[]) => ({ data: { items, total: items.length } });
let answers: Record<string, unknown>;

const show = () =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><PatientWorkspacePage /></QueryClientProvider>);
const asked = () => get.mock.calls.map(([url]) => url);

beforeEach(() => {
  answers = {
    '/patients/p1': { data: { data: patient } },
    '/marketplace/installed': { data: { data: [{ product_key: 'exercise-prescription', status: 'enabled', is_effective: true }] } },
    '/appointments': list({ id: 'v', scheduled_at: '2026-12-31T04:30:00Z', status: 'no_show', therapist_name: 'Ravi K' }),
    '/assessments': list({ id: 'n', created_at: '2026-12-20T05:00:00Z', is_reassessment: false, finalized: true, author_name: 'Dr. X', form_data: { subjective: 'the note' }, updated_at: 'v1' }),
    '/treatments': list({ id: 't', treatment_date: '2026-12-10T05:00:00Z', treatment: 'IFT', pain_score: 4 }),
    '/prescriptions': { data: { data: [{ id: 'rx', number: 'ADP-RX-000001', created_at: '2026-12-15T05:00:00Z', items: [{}] }], meta: { total: 1 } } },
    '/invoices': list({ id: 'i', patient_id: 'p1', invoice_number: 'INV-1', issue_date: '2026-12-12T05:00:00Z', total_amount: '500.00', status: 'partial' }),
    '/patients/p1/documents': list({ id: 'd', label: 'MRI', created_at: '2026-12-11T05:00:00Z' }),
  };
  get.mockImplementation(async (url) => {
    if (answers[url] instanceof Error) throw answers[url];
    return (answers[url] ?? { data: { data: [] } }) as never;
  });
  useAuthStore.setState({
    userId: 'u', clinicId: 'c', isAuthenticated: true, role: 'therapist' as never,
    capabilities: Object.fromEntries(['patients', 'appointments', 'assessments', 'treatments', 'prescriptions', 'invoices', 'documents'].map((k) => [`${k}.view`, 'all'])),
  });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });

const titles = () => screen.getAllByRole('listitem').map((li) => li.querySelector('.font-semibold')!.textContent);

it('lists everything newest first and opens it (LIVE-D1)', async () => {
  show();
  await screen.findByText('Visit');
  expect(titles()).toEqual(['Visit', 'SOAP note', 'Exercise prescription', 'Invoice INV-1', 'MRI', 'Treatment session', 'Patient record created']);
  expect(screen.getByText('31 Dec 2026, 10:00 AM')).toBeTruthy();
  expect(screen.getByRole('link', { name: 'Visit' }).getAttribute('href')).toBe('/appointments?date=2026-12-31');
  expect(screen.getByText('₹500.00 · Partly paid')).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: 'SOAP note' }));
  expect(await screen.findByDisplayValue('the note')).toBeTruthy();
});

it('front desk: asks for nothing the person has no access to', async () => {
  useAuthStore.setState({ role: 'front_desk' as never, capabilities: { 'patients.view': 'all', 'appointments.view': 'all', 'invoices.view': 'all', 'treatments.view': 'none' } });
  show();
  await screen.findByText('Visit');
  expect(titles()).toEqual(['Visit', 'Invoice INV-1', 'Patient record created']);
  for (const url of ['/assessments', '/treatments', '/prescriptions', '/patients/p1/documents']) expect(asked()).not.toContain(url);
});

it('prescriptions are not asked for when the clinic does not have them', async () => {
  answers['/marketplace/installed'] = { data: { data: [] } };
  show();
  await screen.findByText('Visit');
  await waitFor(() => expect(asked()).toContain('/marketplace/installed'));
  expect(asked()).not.toContain('/prescriptions');
});

it('one list that fails says so, the others stay', async () => {
  answers['/invoices'] = new Error('x');
  show();
  expect(await screen.findByText('Could not load invoices.')).toBeTruthy();
  expect(await screen.findByText('Treatment session')).toBeTruthy();
});

it('a failed load is not "Patient not found"; a removed patient is (BT-B9)', async () => {
  answers['/patients/p1'] = Object.assign(new Error('x'), { response: { status: 500 } });
  show();
  expect(await screen.findByText('Could not load this patient.')).toBeTruthy();
  expect(screen.queryByText('Patient not found')).toBeNull();
  answers['/patients/p1'] = { data: { data: patient } };
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
  expect(await screen.findByRole('heading', { name: 'Asha Rao' })).toBeTruthy();
  cleanup();
  answers['/patients/p1'] = Object.assign(new Error('x'), { response: { status: 404 } });
  show();
  expect(await screen.findByText('Patient not found')).toBeTruthy();
});

it('shows the stored age, or the date of birth in house format (LIVE-D2, S-dob)', async () => {
  show();
  expect((await screen.findByText(/^Age:/)).textContent).toBe('Age: 41');
  cleanup();
  answers['/patients/p1'] = { data: { data: { ...patient, age: null, date_of_birth: '2001-05-21' } } };
  show();
  expect((await screen.findByText(/^DOB:/)).textContent).toBe('DOB: 21 May 2001');
  expect(screen.getByText(/^Age:/).textContent).toMatch(/^Age: \d+$/);
});

it('the timeline uses the words of the billing screens for an invoice', async () => {
  const states = ['issued', 'unpaid', 'overdue', 'partial', 'paid', 'cancelled', 'draft'];
  answers['/invoices'] = list(...states.map((status, n) => ({ id: `i${n}`, patient_id: 'p1', invoice_number: `INV-${n}`, issue_date: `2026-11-1${9 - n}T05:00:00Z`, total_amount: '5.00', status })));
  show();
  await screen.findByText('Invoice INV-0');
  expect(screen.getAllByText(/^₹5\.00 · /).map((el) => el.textContent!.split(' · ')[1])).toEqual(['Unpaid', 'Unpaid', 'Overdue', 'Partly paid', 'Paid', 'Cancelled', 'Draft']);
});
