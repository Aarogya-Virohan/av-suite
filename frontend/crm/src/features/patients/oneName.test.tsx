import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

vi.mock('../../lib/api-client', () => ({
  apiClient: { get: vi.fn(), post: vi.fn(), delete: vi.fn(), patch: vi.fn() },
  apiErrorCode: () => undefined,
  API_BASE_URL: '',
}));
vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));
vi.mock('next/navigation', () => ({
  useParams: () => ({ id: 'p1' }), useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => '/patients', useSearchParams: () => new URLSearchParams(),
}));
vi.mock('../../components/layout/AppShell', () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock('../screening/PriorityContacts', () => ({ PriorityContactStrip: () => null }));

import { toast } from 'sonner';
import { apiClient } from '../../lib/api-client';
import { useAuthStore } from '../../store';
import { patientFormSchema } from '../../lib/schemas';
import PatientsPage from '../../app/(dashboard)/patients/page';
import PatientWorkspacePage from '../../app/(dashboard)/patients/[id]/page';
import { InvoicePreviewModal } from '../billing/components/InvoicePreviewModal';
import { AddPatientSlideOver } from './components/AddPatientSlideOver';
import { EditPatientSlideOver } from './components/EditPatientSlideOver';

const api = apiClient as unknown as Record<'get' | 'post' | 'patch', ReturnType<typeof vi.fn>>;
const one = {
  id: 'p1', clinic_id: 'c1', display_number: 7, first_name: 'Asha', last_name: '', age: 41, date_of_birth: null, phone: '+919876501234',
  gender: null, chief_complaint: 'Knee pain', referral_source: null, status: 'active', created_at: '2026-12-01T05:00:00Z', updated_at: 'T1',
};
const show = (ui: React.ReactElement) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);
const type = (id: string, value: string) => fireEvent.change(document.getElementById(id)!, { target: { value } });
const press = (name: string | RegExp) => fireEvent.click(screen.getByRole('button', { name }));

beforeEach(() => {
  vi.clearAllMocks();
  api.get.mockImplementation(async (url: string) => ({
    data: url === '/patients/p1' ? { data: one } : url === '/patients' ? { data: [one], meta: { total: 1 } } : { data: [], items: [], total: 0 },
  }));
  api.post.mockResolvedValue({ data: { data: one } });
  api.patch.mockResolvedValue({ data: { data: one } });
  useAuthStore.setState({ isAuthenticated: true, role: 'front_desk', clinic: { name: 'Demo', code: 'ADP' }, capabilities: { 'patients.view': 'all', 'patients.create': 'all', 'patients.edit': 'all', 'patients.delete': 'all' } } as never);
});
afterEach(cleanup);

describe('Add Patient and Edit Patient with one name', () => {
  const fillAdd = (last: string) => {
    api.get.mockResolvedValue({ data: { data: [], meta: { total: 0 } } });
    show(<AddPatientSlideOver isOpen onClose={() => {}} />);
    expect(screen.getByLabelText('Last Name')).toBeTruthy();
    type('add-patient-first', 'Asha');
    type('add-patient-last', last);
    type('add-patient-phone', '9876501234');
    type('add-patient-complaint', 'Knee pain');
  };

  it.each(['', '   '])('saves without a last name (%j)', async (last) => {
    fillAdd(last);
    type('add-patient-age', '41');
    press('Save Patient');
    await waitFor(() => expect(api.post).toHaveBeenCalledTimes(1));
    expect(api.post.mock.calls[0][1]).toMatchObject({ first_name: 'Asha', last_name: '' });
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith('Patient Asha created successfully'));
  });

  it('still checks everything else, also when the last name is empty', async () => {
    fillAdd('');
    type('add-patient-first', '');
    press('Save Patient');
    expect(await screen.findByText('First name is required')).toBeTruthy();
    expect(screen.getByText('Enter the age or the date of birth')).toBeTruthy();
    type('add-patient-first', 'Asha');
    type('add-patient-age', '200');
    press('Save Patient');
    expect(await screen.findByText(/Age must be a whole number/)).toBeTruthy();
    expect(screen.queryByText('Last name is required')).toBeNull();
    expect(api.post).not.toHaveBeenCalled();
  });

  it('a last name in other letters is still told', async () => {
    fillAdd('राव');
    type('add-patient-age', '41');
    press('Save Patient');
    expect(await screen.findByText('Use English letters for the name')).toBeTruthy();
    expect(api.post).not.toHaveBeenCalled();
  });

  it('Edit Patient can take the last name away', async () => {
    api.get.mockResolvedValue({ data: { data: [], meta: { total: 0 } } });
    show(<EditPatientSlideOver isOpen onClose={() => {}} patient={{ ...one, last_name: 'Rao' } as never} />);
    type('edit-patient-last', '');
    press('Save Changes');
    await waitFor(() => expect(api.patch).toHaveBeenCalledTimes(1));
    expect(api.patch.mock.calls[0][1]).toEqual({ last_name: '', expected_updated_at: 'T1' });
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith('Patient Asha updated successfully'));
  });

  it('the schema of the public form still asks for it', () => {
    const result = patientFormSchema.safeParse({ ...one, age: '41' });
    expect(result.error?.issues.map((i) => i.message)).toEqual(['Last name is required']);
  });
});

describe('a patient with one name on the screens', () => {
  const clean = () => expect(document.body.textContent).not.toMatch(/undefined|null|Asha {2}|Asha [,.?]/);

  it('patient list: name, initials and WhatsApp greeting', async () => {
    const open = vi.spyOn(window, 'open').mockReturnValue(null);
    show(<PatientsPage />);
    const name = (await screen.findAllByText('Asha'))[0];
    expect(name.textContent).toBe('Asha');
    expect(screen.getAllByText('A').length).toBeGreaterThan(0);
    fireEvent.click(screen.getAllByTitle('Send WhatsApp message to Asha')[0]);
    expect(decodeURIComponent(String(open.mock.calls[0][0]))).toContain('Hi Asha, greetings from Demo.');
    clean();
  });

  it('patient page: heading, initials and the question before deleting', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    show(<PatientWorkspacePage />);
    expect((await screen.findByRole('heading', { level: 1 })).textContent).toBe('Asha');
    expect(screen.getByText('A')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /Delete/ }));
    expect(confirm).toHaveBeenCalledWith('Are you sure you want to delete Asha?');
    clean();
  });

  it('invoice window without a stored name takes the one of the patient', async () => {
    const invoice = { id: 'i', invoice_number: 'INV-1', patient_id: 'p1', status: 'issued', items: [], line_items: [], subtotal: '1.00', total_amount: '1.00', paid_amount: '0.00', issue_date: '2026-12-01T06:00:00Z' };
    show(<InvoicePreviewModal isOpen onClose={() => {}} invoice={invoice as never} />);
    expect((await screen.findByText('Asha')).textContent).toBe('Asha');
    clean();
  });
});
