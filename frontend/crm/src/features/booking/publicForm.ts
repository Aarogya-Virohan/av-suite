/* What the public patient form sends, and how a refusal is worded. */
import { toPatientPayload, type PatientFormValues } from '../../lib/schemas';
import type { Dictionary } from '../../lib/i18n';
import type { PendingDocument } from '../patients/components/NewPatientDocuments';

export const MAX_FORM_FILES = 5;
export const SLOTS = ['09:00 AM', '10:00 AM', '11:30 AM', '02:00 PM', '04:00 PM', '06:00 PM'];

export const EMPTY_PATIENT: PatientFormValues = {
  first_name: '',
  last_name: '',
  age: '',
  date_of_birth: '',
  phone: '',
  gender: '',
  chief_complaint: '',
  referral_source: null,
  status: 'active',
};

export interface VisitChoices {
  preferredDate: string;
  preferredSlot: string;
  language: string;
  website: string;
  turnstileToken: string | null;
}

/** The same patient payload staff send, without the staff-only status. */
export function submissionData(values: PatientFormValues, extra: VisitChoices) {
  const { status: _staffOnly, ...patient } = toPatientPayload(values);
  return {
    ...patient,
    chief_complaint: patient.chief_complaint.trim(),
    preferred_date: extra.preferredDate || null,
    preferred_slot: extra.preferredDate && extra.preferredSlot ? extra.preferredSlot : null,
    preferred_language: extra.language,
    consent: true,
    website: extra.website || null,
    turnstile_token: extra.turnstileToken || undefined,
  };
}

export function submissionBody(data: ReturnType<typeof submissionData>, documents: PendingDocument[]): FormData {
  const body = new FormData();
  body.append('data', JSON.stringify(data));
  for (const doc of documents) {
    body.append('files', doc.file, doc.file.name);
    body.append('categories', doc.category);
  }
  return body;
}

/** Patients read only our own words, never the server's. */
export function submissionError(status: number | undefined, t: Dictionary): string {
  switch (status) {
    case 429:
      return t.errors.tooMany;
    case 413:
      return t.errors.tooLarge;
    case 415:
      return t.errors.badFile;
    case 404:
      return t.unavailable;
    case 503:
      return t.errors.storage;
    case 400:
    case 422:
      return t.errors.details;
    default:
      return t.errors.generic;
  }
}
