import React from 'react';
import '../../lib/i18n/test-support';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { apiClient } from '../../lib/api-client';
import { useAuthStore } from '../../store';
import { describeAudit } from '../audit/describe';
import { requestKind, timeToInput, type FormRequest } from './requests';
import { RequestQueue } from './components/RequestQueue';
import { RequestReviewSlideOver } from './components/RequestReviewSlideOver';
import { BookingLinkCard } from './components/BookingLinkCard';

vi.mock('../../lib/api-client', () => ({ apiClient: { get: vi.fn(), post: vi.fn() }, apiErrorCode: vi.fn(), API_BASE_URL: '' }));
vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));

const get = vi.mocked(apiClient.get);
const post = vi.mocked(apiClient.post);
const original = useAuthStore.getState();

const request: FormRequest = {
  id: 'r1', name: 'Asha Verma', phone: '+919876501234', age: 34, chief_complaint: 'Knee pain',
  preferred_date: null, preferred_language: 'hi', status: 'pending', created_at: '2026-12-08T05:00:00Z', document_count: 2,
};
const detail = {
  ...request,
  consent_at: '2026-12-08T05:00:00Z',
  documents: [
    { id: 'd1', restricted: true, can_open: false, label: 'Clinical document', category: null, file_type: '', file_size: null },
    { id: 'd2', restricted: false, can_open: true, label: 'aadhaar.png', category: 'id_proof', file_type: 'image/png', file_size: 2048 },
  ],
  matches: [
    { id: 'p1', name: 'Ravi Verma', age: 60, patient_number: 'DPH-000001' },
    { id: 'p2', name: 'Meena Verma', age: null, patient_number: 'DPH-000002' },
  ],
};

beforeEach(() => {
  useAuthStore.setState({
    role: 'front_desk' as never,
    capabilities: { 'booking.view': 'all', 'booking.approve': 'all', 'appointments.create': 'all' } as never,
  });
  get.mockImplementation(async (url: string) =>
    url === '/appointments/therapists'
      ? ({ data: { data: [{ id: 't1', name: 'Dr Neha' }] } } as never)
      : ({ data: { data: detail } } as never),
  );
  post.mockResolvedValue({ data: { data: {} } } as never);
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  useAuthStore.setState({ role: original.role, capabilities: original.capabilities });
});

const review = async (onClose = vi.fn(), onChanged = vi.fn()) => {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
      <RequestReviewSlideOver request={request} onClose={onClose} onChanged={onChanged} />
    </QueryClientProvider>,
  );
  await screen.findByText('Which patient is this?');
  return { onClose, onChanged };
};

describe('queue', () => {
  it('says whether to visit or to contact, and shows the language', () => {
    const onReview = vi.fn();
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
        <RequestQueue
          requests={[request, { ...request, id: 'r2', name: 'Imran Ali', preferred_date: '2026-12-12', preferred_time: '10:00:00', preferred_language: 'en', status: 'approved' }]}
          onReview={onReview}
        />
      </QueryClientProvider>,
    );
    const kinds = screen.getAllByTestId('request-kind').map((el) => el.textContent);
    expect(kinds[0]).toBe('Please contact');
    expect(kinds[1]).toMatch(/^Visit requested .*12 Dec.*2026, 10:00 AM$/);
    expect(screen.getAllByTestId('request-language').map((el) => el.textContent)).toEqual(['Language: Hindi', 'Language: English']);
    expect(screen.getByText('New')).toBeTruthy();
    expect(screen.getByText('Added')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Review the form of Asha Verma' }));
    expect(onReview).toHaveBeenCalledWith(request);
  });

  it('reads the time the patient picked', () => {
    expect(timeToInput('14:00:00')).toBe('14:00');
    expect(timeToInput('09:05')).toBe('09:05');
    expect(timeToInput(null)).toBe('09:00');
    expect(requestKind({ preferred_date: null })).toBe('Please contact');
    expect(requestKind({ preferred_date: '2026-12-12', preferred_time: '22:35:00' })).toMatch(/12 Dec.*2026, 10:35 PM$/);
    expect(requestKind({ preferred_date: '2026-12-12', preferred_time: null })).not.toContain(',  ');
  });
});

describe('choosing the patient', () => {
  it('lists every match, preselects nobody and asks before saving', async () => {
    await review();
    const radios = screen.getAllByRole('radio') as HTMLInputElement[];
    expect(radios).toHaveLength(3);
    expect(radios.some((r) => r.checked)).toBe(false);
    expect(screen.getByText('Age 60 · DPH-000001')).toBeTruthy();
    expect(screen.getByText('Age not recorded · DPH-000002')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Add patient only' }));
    expect(screen.getByRole('alert').textContent).toBe('Choose the patient or create a new one.');
    expect(post).not.toHaveBeenCalled();
    // the clinical file shows only that it is there
    expect(screen.getByText('Clinical document')).toBeTruthy();
    expect(screen.getAllByRole('button', { name: /View|Download/ })).toHaveLength(1);
  });

  it('adds only, for the chosen patient, without a therapist', async () => {
    const { onClose, onChanged } = await review();
    fireEvent.click(screen.getByText('Meena Verma'));
    fireEvent.click(screen.getByRole('button', { name: 'Add patient only' }));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(onChanged).toHaveBeenCalled();
    expect(post).toHaveBeenCalledWith('/appointment-requests/r1/approve', { patient_id: 'p2', book_appointment: false });
  });

  it('new patient and book needs a therapist', async () => {
    await review();
    fireEvent.click(screen.getByText('New patient'));
    fireEvent.click(screen.getByRole('button', { name: 'Add patient and book' }));
    expect(screen.getByRole('alert').textContent).toBe('Select a therapist to book the visit.');
    await screen.findByRole('option', { name: 'Dr Neha' });
    fireEvent.change(screen.getByLabelText('Therapist (needed to book)'), { target: { value: 't1' } });
    fireEvent.change(screen.getByLabelText('Date'), { target: { value: '2099-01-05' } });
    fireEvent.change(screen.getByLabelText('Time'), { target: { value: '11:15' } });
    fireEvent.click(screen.getByRole('button', { name: 'Add patient and book' }));
    await waitFor(() => expect(post).toHaveBeenCalled());
    expect(post).toHaveBeenCalledWith('/appointment-requests/r1/approve', {
      create_new: true, book_appointment: true, therapist_id: 't1', scheduled_date: '2099-01-05', start_time: '11:15',
    });
  });

  it('books at the time the patient picked unless staff change it', async () => {
    get.mockImplementation(async (url: string) =>
      url === '/appointments/therapists'
        ? ({ data: { data: [{ id: 't1', name: 'Dr Neha' }] } } as never)
        : ({ data: { data: { ...detail, preferred_date: '2099-01-05', preferred_time: '16:25:00' } } } as never),
    );
    await review();
    expect((screen.getByLabelText('Time') as HTMLInputElement).value).toBe('16:25');
    fireEvent.click(screen.getByLabelText(/Create a new patient|New patient/));
    fireEvent.change(screen.getByLabelText('Therapist (needed to book)'), { target: { value: 't1' } });
    fireEvent.click(screen.getByRole('button', { name: 'Add patient and book' }));
    await waitFor(() => expect(post).toHaveBeenCalled());
    expect(post).toHaveBeenCalledWith('/appointment-requests/r1/approve', expect.objectContaining({ scheduled_date: '2099-01-05', start_time: '16:25' }));
  });

  it('declines only after a second click', async () => {
    await review();
    fireEvent.click(screen.getByRole('button', { name: 'Decline' }));
    expect(post).not.toHaveBeenCalled();
    expect(screen.getByText(/Its documents will be removed/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Yes, decline' }));
    await waitFor(() => expect(post).toHaveBeenCalledWith('/appointment-requests/r1/reject'));
  });
});

describe('QR and link', () => {
  it('shows the QR with the clinic name, and copy, download and print', () => {
    const writeText = vi.fn(async () => {});
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
    window.print = vi.fn();
    render(<BookingLinkCard url="https://example.test/booking/demo" clinicName="Demo Physio" />);
    const box = screen.getByTestId('booking-qr');
    expect(box.querySelector('canvas')).toBeTruthy();
    expect(box.textContent).toContain('Demo Physio');
    expect(box.className).toContain('print-area');
    expect(screen.getByRole('button', { name: 'Download QR' })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Copy' }));
    expect(writeText).toHaveBeenCalledWith('https://example.test/booking/demo');
    fireEvent.click(screen.getByRole('button', { name: 'Print' }));
    expect(window.print).toHaveBeenCalled();
  });
});

describe('audit wording', () => {
  it.each([
    ['appointment_request', 'form_received', 'Patient form received'],
    ['appointment_request', 'form_patient_added', 'Patient added from form'],
    ['appointment_request', 'form_linked', 'Form linked to Meena Verma'],
    ['appointment_request', 'form_declined', 'Form declined'],
    ['document', 'form_document_added', 'Document added from form'],
  ])('%s %s', (entity_type, action, heading) => {
    const line = describeAudit({
      id: 'a', entity_type, action, details: {}, created_at: '2026-12-08T05:00:00Z',
      context: { actor: 'Front Desk', patient: 'Meena Verma' },
    } as never);
    expect(line.heading).toBe(heading);
    expect(line.action).not.toMatch(/_/);
  });
});
