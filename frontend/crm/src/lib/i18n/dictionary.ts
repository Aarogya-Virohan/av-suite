/*
 * The shape of the patient form's words. Every language follows this shape;
 * the words themselves are flat key -> text files (en/booking.json here, the
 * other languages on the backend), turned into this shape by buildDictionary.
 */
import type { PatientFieldsCopy } from '../../features/patients/patientFieldsCopy';
import type { ClockCopy } from '../../features/booking/ClockTimePicker';
import type { DocumentPickerCopy } from '../../features/patients/components/NewPatientDocuments';

export type PatientDocumentCategory = 'medical_report' | 'x_ray_scan' | 'lab_result' | 'prescription' | 'id_proof';

export interface Dictionary {
  code: string;
  /** The language's own name, shown on the menu. */
  name: string;
  /** What staff see in the queue (always English). */
  staffName: string;
  title: string;
  /** Name of the language menu, for screen readers. */
  languageLabel: string;
  loading: string;
  unavailable: string;
  loadFailed: string;
  tryAgain: string;
  intro: string;
  fields: PatientFieldsCopy;
  documents: DocumentPickerCopy;
  categories: Record<PatientDocumentCategory, string>;
  visitSection: string;
  visitHelp: string;
  preferredDate: string;
  preferredTime: string;
  anyTime: string;
  clock: ClockCopy;
  consent: string;
  consentMissing: string;
  submit: string;
  sending: string;
  checkFields: string;
  securityCheck: string;
  thankYou: string;
  successWithDate: string;
  successNoDate: string;
  sendAnother: string;
  errors: {
    tooMany: string;
    tooLarge: string;
    badFile: string;
    storage: string;
    details: string;
    generic: string;
  };
}
