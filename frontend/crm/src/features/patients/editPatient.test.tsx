import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { toast } from 'sonner';
import { apiClient } from '../../lib/api-client';
import { useAuthStore } from '../../store';
import type { Patient } from '../../types/api';
import { AddPatientSlideOver } from './components/AddPatientSlideOver';
import { EditPatientSlideOver } from './components/EditPatientSlideOver';

vi.mock('../../lib/api-client', () => ({
  apiClient: { get: vi.fn(), post: vi.fn(), delete: vi.fn(), patch: vi.fn() },
  apiErrorCode: (e: { apiErrorCode?: string }) => e?.apiErrorCode,
  API_BASE_URL: '',
}));
vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));

const get = vi.mocked(apiClient.get);
const post = vi.mocked(apiClient.post);
const patch = vi.mocked(apiClient.patch);
const original = useAuthStore.getState();

const patient = (extra: Partial<Patient> = {}) =>
  ({
    id: 'p1', clinic_id: 'c1', display_number: 7, first_name: 'Asha', last_name: 'Verma', age: 41, date_of_birth: null,
    phone: '+919876501234', gender: 'female', chief_complaint: 'Knee pain', referral_source: null, status: 'active',
    preferred_language: null, user_id: null, created_at: '', updated_at: 'T1', ...extra,
  }) as unknown as Patient;

const page = (...rows: Patient[]) => ({ data: { data: rows, meta: { total: rows.length } } }) as never;
let client: QueryClient;
const tree = (node: React.ReactElement) => <QueryClientProvider client={client}>{node}</QueryClientProvider>;
const field = (id: string) => document.getElementById(id) as HTMLInputElement;
const type = (id: string, value: string) => fireEvent.change(field(id), { target: { value } });
const press = (name: RegExp | string) => fireEvent.click(screen.getByRole('button', { name }));
/** Long enough to have read a hint that just came up. */
const readIt = () => act(async () => { await new Promise((r) => setTimeout(r, 750)); });
const sent = (n = 0) => patch.mock.calls[n][1] as Record<string, unknown>;

beforeEach(() => {
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  useAuthStore.setState({ role: 'admin' as never, capabilities: { 'patients.view': 'all' } as never });
  get.mockResolvedValue(page());
  post.mockResolvedValue({ data: { data: { id: 'p9' } } } as never);
  patch.mockImplementation(async (_url, body) => ({ data: { data: { ...patient(), ...(body as object), updated_at: 'T2' } } }) as never);
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  useAuthStore.setState({ role: original.role, capabilities: original.capabilities });
});

const openEdit = (p: Patient, onClose = vi.fn()) => ({ onClose, ...render(tree(<EditPatientSlideOver isOpen onClose={onClose} patient={p} />)) });

describe('Edit Patient sends only what was changed (BT-B7)', () => {
  it('one field, with the version the form was filled from', async () => {
    openEdit(patient());
    type('edit-patient-complaint', 'Hip pain');
    press('Save Changes');
    await waitFor(() => expect(patch).toHaveBeenCalledTimes(1));
    expect(sent()).toEqual({ chief_complaint: 'Hip pain', expected_updated_at: 'T1' });
  });

  it('age and date of birth together, because the server compares them', async () => {
    openEdit(patient());
    type('edit-patient-age', '42');
    press('Save Changes');
    await waitFor(() => expect(patch).toHaveBeenCalledTimes(1));
    expect(sent()).toEqual({ age: 42, date_of_birth: null, expected_updated_at: 'T1' });
  });

  it('keeps the typed text when the patient behind the form is loaded again', () => {
    const { rerender } = openEdit(patient());
    type('edit-patient-complaint', 'Typed');
    rerender(tree(<EditPatientSlideOver isOpen onClose={() => {}} patient={patient({ phone: '+919822222222', updated_at: 'T5' })} />));
    expect(field('edit-patient-complaint').value).toBe('Typed');
  });

  it('uses the new version after its own save', async () => {
    openEdit(patient());
    type('edit-patient-complaint', 'One');
    press('Save Changes');
    await waitFor(() => expect(patch).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(field('edit-patient-first').closest('form')!.querySelector<HTMLButtonElement>('[type=submit]')!.disabled).toBe(false));
    type('edit-patient-complaint', 'Two');
    press('Save Changes');
    await waitFor(() => expect(patch).toHaveBeenCalledTimes(2));
    expect(sent(1)).toEqual({ chief_complaint: 'Two', expected_updated_at: 'T2' });
    expect((client.getQueryData(['patients', 'p1']) as Patient).updated_at).toBe('T2');
  });

  it('changed elsewhere: says so, keeps the text, and Reload shows the new version', async () => {
    patch.mockRejectedValueOnce(Object.assign(new Error('x'), { apiErrorCode: 'CHANGED_ELSEWHERE' }));
    const { onClose } = openEdit(patient());
    type('edit-patient-complaint', 'Mine');
    press('Save Changes');
    expect((await screen.findByRole('alert')).textContent).toContain('Someone else changed this in the meantime.');
    expect(field('edit-patient-complaint').value).toBe('Mine');
    expect(onClose).not.toHaveBeenCalled();
    expect(toast.success).not.toHaveBeenCalled();

    get.mockResolvedValue({ data: { data: patient({ chief_complaint: 'Theirs', referral_source: 'A neighbour', updated_at: 'T7' }) } } as never);
    press('Reload');
    await waitFor(() => expect(field('edit-patient-complaint').value).toBe('Theirs'));
    expect(field('edit-patient-referral-other').value).toBe('A neighbour');
    expect(screen.queryByRole('alert')).toBeNull();
    type('edit-patient-complaint', 'Both');
    press('Save Changes');
    await waitFor(() => expect(patch).toHaveBeenCalledTimes(2));
    expect(sent(1)).toEqual({ chief_complaint: 'Both', expected_updated_at: 'T7' });
  });
});

describe('old patients stay editable (LIVE-D7)', () => {
  it('without a complaint and a last name, and with a name in other letters', async () => {
    openEdit(patient({ first_name: 'आशा', last_name: '', chief_complaint: null as never }));
    type('edit-patient-phone', '9822222222');
    press('Save Changes');
    await waitFor(() => expect(patch).toHaveBeenCalledTimes(1));
    expect(sent()).toEqual({ phone: '+919822222222', expected_updated_at: 'T1' });
  });

  it('but what is changed is checked, and so is the rest', async () => {
    openEdit(patient({ chief_complaint: null as never }));
    type('edit-patient-first', '  ');
    type('edit-patient-age', '200');
    press('Save Changes');
    expect(await screen.findByText('First name is required')).toBeTruthy();
    expect(screen.getByText(/Age must be a whole number/)).toBeTruthy();
    expect(screen.queryByText('Chief complaint is required')).toBeNull();
    expect(patch).not.toHaveBeenCalled();
  });

  it('a complaint cannot be cleared', async () => {
    openEdit(patient());
    type('edit-patient-complaint', '   ');
    press('Save Changes');
    expect(await screen.findByText('Chief complaint is required')).toBeTruthy();
    expect(patch).not.toHaveBeenCalled();
  });
});

describe('the same phone number (LIVE-B6)', () => {
  const twin = patient({ id: 'p5', first_name: 'Ravi', last_name: 'Verma', display_number: 5 });
  const fillAdd = () => {
    render(tree(<AddPatientSlideOver isOpen onClose={() => {}} />));
    type('add-patient-first', 'Meera');
    type('add-patient-last', 'Verma');
    type('add-patient-age', '9');
    type('add-patient-complaint', 'Flat feet');
    type('add-patient-phone', '98765 01234');
  };

  it('shows who has it and lets the person go on', async () => {
    // a second row only contains the digits: not the same number
    get.mockResolvedValue(page(twin, patient({ id: 'p6', first_name: 'Other', phone: '+9198765012345' })));
    fillAdd();
    const link = await screen.findByRole('link', { name: /Ravi Verma/ });
    expect(link.getAttribute('href')).toBe('/patients/p5');
    expect(screen.queryByText(/Other Verma/)).toBeNull();
    expect(get.mock.calls[0][1]).toMatchObject({ params: { search: '+919876501234' } });
    // a click that lands just as the hint comes up does not save yet
    press('Save anyway');
    await readIt();
    expect(post).not.toHaveBeenCalled();
    press('Save anyway');
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
  });

  it('a quick Save waits for the answer, shows it once, and then saves', async () => {
    let answer: (v: never) => void = () => {};
    get.mockImplementation(() => new Promise((done) => (answer = done)));
    fillAdd();
    press('Save Patient');
    await act(async () => { await new Promise((r) => setTimeout(r, 20)); });
    expect(post).not.toHaveBeenCalled();
    await act(async () => answer(page(twin)));
    await screen.findByRole('link', { name: /Ravi Verma/ });
    expect(post).not.toHaveBeenCalled();
    await waitFor(() => expect((screen.getByRole('button', { name: 'Save anyway' }) as HTMLButtonElement).disabled).toBe(false));
    await readIt();
    press('Save anyway');
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
  });

  it('never blocks: a failed lookup saves', async () => {
    get.mockRejectedValue(new Error('down'));
    fillAdd();
    press('Save Patient');
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
  });

  it('never blocks: a lookup that never answers saves after 4 seconds', async () => {
    get.mockImplementation(() => new Promise(() => {}));
    fillAdd();
    press('Save Patient');
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1), { timeout: 5500 });
  }, 9000);

  it('no request and no hint without access to patients', async () => {
    useAuthStore.setState({ capabilities: { 'patients.create': 'all', 'patients.view': 'none' } as never });
    fillAdd();
    press('Save Patient');
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    expect(get).not.toHaveBeenCalled();
  });

  it('Edit asks only for a changed number and never names the patient himself', async () => {
    get.mockResolvedValue(page(patient({ phone: '+919812300001' }), patient({ id: 'p5', first_name: 'Ravi', phone: '+919812300001' })));
    openEdit(patient());
    await act(async () => { await new Promise((r) => setTimeout(r, 20)); });
    expect(get).not.toHaveBeenCalled();
    type('edit-patient-phone', '9812300001');
    await screen.findByRole('link', { name: /Ravi Verma/ });
    expect(screen.getAllByRole('link')).toHaveLength(1);
    await readIt();
    press('Save anyway');
    await waitFor(() => expect(sent()).toEqual({ phone: '+919812300001', expected_updated_at: 'T1' }));
  });
});

describe('only spaces (BT-D10)', () => {
  it('Add Patient refuses them in the first name and the complaint', async () => {
    render(tree(<AddPatientSlideOver isOpen onClose={() => {}} />));
    for (const f of ['first', 'last', 'complaint']) type(`add-patient-${f}`, '   ');
    type('add-patient-age', '9');
    type('add-patient-phone', '9876501234');
    press('Save Patient');
    for (const m of ['First name is required', 'Chief complaint is required']) expect(await screen.findByText(m)).toBeTruthy();
    // The last name is optional for staff.
    expect(screen.queryByText('Last name is required')).toBeNull();
    expect(post).not.toHaveBeenCalled();
  });
});
