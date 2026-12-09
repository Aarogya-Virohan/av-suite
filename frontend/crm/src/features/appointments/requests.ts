/* The front desk queue of patient forms: types, wording and calls. */
import { apiClient, API_BASE_URL } from '../../lib/api-client';
import { getStoredToken } from '../../lib/auth';
import { formatTime12 } from '../booking/ClockTimePicker';

export interface FormRequest {
  id: string;
  name: string;
  phone: string;
  first_name?: string | null;
  last_name?: string | null;
  age?: number | null;
  date_of_birth?: string | null;
  gender?: string | null;
  chief_complaint?: string | null;
  referral_source?: string | null;
  notes?: string | null;
  preferred_date?: string | null;
  /** "HH:MM:SS", the time the patient picked. */
  preferred_time?: string | null;
  preferred_language?: string | null;
  consent_at?: string | null;
  status: 'pending' | 'approved' | 'rejected';
  created_at: string;
  document_count?: number;
}

export interface FormDocument {
  id: string;
  restricted: boolean;
  can_open: boolean;
  label: string;
  category: string | null;
  file_type: string;
  file_size: number | null;
}

export interface PatientMatch {
  id: string;
  name: string;
  age: number | null;
  patient_number: string;
}

export interface FormRequestDetail extends FormRequest {
  documents: FormDocument[];
  matches: PatientMatch[];
}

export const STATUS_LABEL: Record<FormRequest['status'], string> = {
  pending: 'New',
  approved: 'Added',
  rejected: 'Declined',
};

const day = new Intl.DateTimeFormat('en-IN', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' });

export function readableDate(value: string): string {
  const date = new Date(`${value}T00:00:00`);
  return Number.isNaN(date.getTime()) ? value : day.format(date);
}

/** What the patient asked for: a visit on a date, or a call back. */
export function requestKind(req: Pick<FormRequest, 'preferred_date' | 'preferred_time'>): string {
  if (!req.preferred_date) return 'Please contact';
  const at = req.preferred_time ? `, ${formatTime12(req.preferred_time)}` : '';
  return `Visit requested ${readableDate(req.preferred_date)}${at}`;
}

/** "14:00:00" to "14:00" for the time input; 09:00 when the patient picked none. */
export function timeToInput(time: string | null | undefined): string {
  const match = /^(\d{2}):(\d{2})/.exec(time ?? '');
  return match ? `${match[1]}:${match[2]}` : '09:00';
}

export const NEW_PATIENT = 'new';
export const CHOOSE_PATIENT = 'Choose the patient or create a new one.';

export async function fetchRequest(id: string): Promise<FormRequestDetail> {
  const res = await apiClient.get(`/appointment-requests/${id}`);
  return res.data?.data ?? res.data;
}

export async function fetchFormDocument(requestId: string, documentId: string): Promise<Blob> {
  const res = await fetch(`${API_BASE_URL}/appointment-requests/${requestId}/documents/${documentId}/download`, {
    headers: { Authorization: `Bearer ${getStoredToken()}` },
  });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new Error(body?.detail?.message || 'Could not open this document. Try again.');
  }
  return res.blob();
}
