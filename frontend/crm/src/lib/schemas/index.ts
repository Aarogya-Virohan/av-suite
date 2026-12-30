import { z } from 'zod';
import { AGE_DOB_MISMATCH, dobError, dobMatchesAge } from '../../features/patients/ageDob';
import { clinicToday } from '../datetime';
import { INVALID_PHONE_MESSAGE, isValidPhone, normalizePhone } from '../phone';

/** One phone rule for every form: a valid number in any format, stored as E.164. */
export const phoneRequired = z.string().refine((v) => isValidPhone(v), { message: INVALID_PHONE_MESSAGE });
/** Same, for a phone field that may stay empty. */
export const phoneOptional = z.string().refine((v) => v.trim() === '' || isValidPhone(v), { message: INVALID_PHONE_MESSAGE });

export const patientStatusSchema = z.enum(['active', 'inactive', 'discharged']);
export const leadStageSchema = z.enum(['new', 'contacted', 'qualified', 'converted', 'lost']);
export const leadSourceSchema = z.enum(['website', 'referral', 'social_media', 'walk_in', 'advertisement', 'other']);
export const appointmentStatusSchema = z.enum(['scheduled', 'completed', 'cancelled', 'no_show']);
export const appointmentSourceSchema = z.enum(['manual', 'public_booking']);
export const packageStatusSchema = z.enum(['active', 'inactive', 'completed', 'expired', 'cancelled']);
export const invoiceStatusSchema = z.enum(['unpaid', 'paid', 'partial', 'draft', 'issued', 'cancelled', 'overdue']);
export const paymentMethodSchema = z.enum(['cash', 'upi', 'card', 'bank_transfer', 'insurance', 'other']);
export const paymentStatusSchema = z.enum(['completed', 'voided']);
// Must match backend DocumentCategory (app/enums/document.py). 'consent' was wrong and every
// consent-form upload failed with 422.
export const documentCategorySchema = z.enum(['medical_report', 'prescription', 'lab_result', 'consent_form', 'x_ray_scan', 'id_proof', 'other']);
export const genderSchema = z.enum(['male', 'female', 'other']);

// Patient Form Schema
//
// Age or date of birth is required (Posture reports need the age). The backend
// enforces the same rule on create and on edit (422 "Age or date of birth is
// required"). Existing patients without either keep working everywhere else;
// editing one asks for it here.
export const MAX_PATIENT_AGE = 130;
export const AGE_OR_DOB_MISSING = 'Enter the age or the date of birth';

/** The server takes names in English letters (app/schemas/patient_fields.py). */
const NAME_PATTERN = /^[A-Za-z0-9][A-Za-z0-9 .'-]{0,99}$/;
export const NAME_NOT_ENGLISH = 'Use English letters for the name';
const nameField = (missing: string) =>
  z
    .string()
    .refine((v) => v.trim() !== '', { message: missing })
    .refine((v) => !v.trim() || NAME_PATTERN.test(v.trim()), { message: NAME_NOT_ENGLISH });

export const patientFormSchema = z
  .object({
    first_name: nameField('First name is required'),
    last_name: nameField('Last name is required'),
    date_of_birth: z.string().nullable().optional(),
    // Typed in a text/number input, so kept as a string until the payload is built.
    age: z.string().nullable().optional(),
    phone: phoneRequired,
    // Optional, as in the backend. Blank ('') means "not recorded"; forms send it
    // as null via toPatientPayload(). The forms used to default to 'male' and
    // 'Direct Walk-in', which stored invented values (and overwrote blanks on edit).
    gender: z.union([genderSchema, z.literal('')]).nullable(),
    chief_complaint: z.string().refine((v) => v.trim() !== '', { message: 'Chief complaint is required' }),
    referral_source: z.string().nullable(),
    // A code the backend offers (see PreferredLanguageField); empty means English.
    preferred_language: z.string().nullable().optional(),
    status: patientStatusSchema,
  })
  .superRefine((values, ctx) => {
    const age = (values.age ?? '').trim();
    if (age) {
      const n = Number(age);
      if (!/^\d+$/.test(age) || n > MAX_PATIENT_AGE) {
        ctx.addIssue({
          code: 'custom',
          path: ['age'],
          message: `Age must be a whole number from 0 to ${MAX_PATIENT_AGE}`,
        });
      }
    } else if (!values.date_of_birth) {
      // Reported once, on age; the form marks both fields.
      ctx.addIssue({ code: 'custom', path: ['age'], message: AGE_OR_DOB_MISSING });
    }
    const badDob = dobError(values.date_of_birth ?? '');
    if (badDob) ctx.addIssue({ code: 'custom', path: ['date_of_birth'], message: badDob });
    // Both given and more than a year apart: one message, on the age field.
    else if (age && /^\d+$/.test(age) && Number(age) <= MAX_PATIENT_AGE && !dobMatchesAge(age, values.date_of_birth)) {
      ctx.addIssue({ code: 'custom', path: ['age'], message: AGE_DOB_MISMATCH });
    }
  });
export type PatientFormValues = z.infer<typeof patientFormSchema>;

/** Form values to API payload: blanks become null so nothing is invented. */
export function toPatientPayload(values: PatientFormValues) {
  const age = (values.age ?? '').trim();
  return {
    ...values,
    first_name: values.first_name.trim(),
    last_name: values.last_name.trim(),
    chief_complaint: values.chief_complaint.trim(),
    // E.164, the one stored format (the form has already checked it is valid).
    phone: normalizePhone(values.phone) ?? values.phone.trim(),
    gender: values.gender ? values.gender : null,
    referral_source: values.referral_source?.trim() ? values.referral_source.trim() : null,
    date_of_birth: values.date_of_birth ? values.date_of_birth : null,
    age: age ? Number(age) : null,
    preferred_language: values.preferred_language ? values.preferred_language : null,
  };
}

// Lead Form Schema
export const leadFormSchema = z.object({
  // Any name is fine for a lead (Hindi too); the patient rule applies when it is converted.
  name: z.string().trim().min(1, 'Enter a name').max(255, 'The name can have at most 255 letters'),
  phone: phoneRequired,
  email: z
    .string()
    .email('Invalid email address')
    .max(255, 'The email address can have at most 255 letters')
    .nullable()
    .optional()
    .or(z.literal('')),
  // Optional, as in the backend; '' (not specified) is sent as null.
  source: z.union([leadSourceSchema, z.literal('')]).nullable(),
  stage: leadStageSchema,
  assigned_to: z.string().nullable().optional(),
  notes: z.string().max(2000, 'Notes can have at most 2000 characters'),
});
export type LeadFormValues = z.infer<typeof leadFormSchema>;

// Appointment Form Schema
export const appointmentFormSchema = z.object({
  patient_id: z.string().min(1, 'Patient selection is required'),
  therapist_id: z.string().min(1, 'Therapist selection is required'),
  appointment_type: z.string(),
  scheduled_at: z.string().min(1, 'Schedule date/time is required'),
  // The same limit as the server (backend/app/schemas/appointment.py).
  duration_minutes: z
    .number({ error: 'Enter the length in minutes' })
    .int('Use whole minutes')
    .min(15, 'Minimum 15 minutes')
    .max(480, 'Maximum 480 minutes (8 hours)'),
  status: appointmentStatusSchema,
  source: appointmentSourceSchema,
});
export type AppointmentFormValues = z.infer<typeof appointmentFormSchema>;

// Treatment Session Form Schema
export const treatmentSessionFormSchema = z.object({
  patient_id: z.string().min(1, 'Patient ID is required'),
  appointment_id: z.string().nullable().optional(),
  therapist_id: z.string().min(1, 'Therapist ID is required'),
  treatment_date: z.string().min(1, 'Treatment date is required'),
  pain_score: z.number().min(0).max(10).nullable().optional(),
  treatment: z.string().trim().min(1, 'Write what was done in this session.'),
  home_advice: z.string().nullable().optional(),
  notes: z.string().nullable().optional(),
});
export type TreatmentSessionFormValues = z.infer<typeof treatmentSessionFormSchema>;

// SOAP Assessment Form Schema
export const soapAssessmentFormSchema = z.object({
  patient_id: z.string().min(1, 'Patient ID is required'),
  appointment_id: z.string().nullable().optional(),
  author_id: z.string().min(1, 'Author ID is required'),
  specialty: z.string().min(1, 'Specialty is required'),
  diagnosis: z.string().nullable().optional(),
  is_reassessment: z.boolean(),
  form_data: z.record(z.string(), z.unknown()),
});
export type SoapAssessmentFormValues = z.infer<typeof soapAssessmentFormSchema>;

// Invoice Item Schema
//
// The limits are those of the server (backend app/schemas/billing.py).
const MAX_AMOUNT = 99999999.99;
const AMOUNT_TOO_LARGE = 'The amount is too large';
export const invoiceItemSchema = z.object({
  description: z.string().trim().min(1, 'Add a description').max(255, 'The description is too long. Use at most 255 characters'),
  quantity: z.number('Enter a quantity').int('Quantity must be a whole number').min(1, 'Quantity must be at least 1').max(2147483647, 'The quantity is too large'),
  unit_price: z.number('Enter a price').min(0, 'The price cannot be below 0').max(MAX_AMOUNT, AMOUNT_TOO_LARGE),
  total_price: z.number().min(0),
  /** UI only: line came from a fee item whose price is fixed (CRM-2). Not sent. */
  fixed_price: z.boolean().optional(),
  /** Fee list entry the line came from; the server checks a fixed price with it. */
  fee_item_id: z.string().optional(),
});
export type InvoiceItemValues = z.infer<typeof invoiceItemSchema>;

// Invoice Form Schema
export const invoiceFormSchema = z.object({
  patient_id: z.string().min(1, 'Patient selection is required'),
  appointment_id: z.string().nullable().optional(),
  // The server refuses a day after today in India.
  issue_date: z
    .string()
    .min(1, 'Issue date is required')
    .refine((v) => v <= clinicToday(), { message: 'The issue date cannot be in the future' }),
  due_date: z.string().nullable().optional(),
  subtotal: z.number().min(0),
  discount_amount: z.number().min(0),
  tax_amount: z.number().min(0),
  total_amount: z.number().min(0),
  notes: z.string(),
  items: z.array(invoiceItemSchema).min(1, 'At least one line item is required'),
});
export type InvoiceFormValues = z.infer<typeof invoiceFormSchema>;

// Payment Form Schema
export const paymentFormSchema = z.object({
  invoice_id: z.string().min(1, 'Invoice ID is required'),
  patient_id: z.string().min(1, 'Patient ID is required'),
  amount: z
    .number('Enter an amount')
    .min(0.01, 'Enter an amount above 0')
    .max(MAX_AMOUNT, AMOUNT_TOO_LARGE)
    .refine((v) => Math.abs(v * 100 - Math.round(v * 100)) < 1e-4, { message: 'Use at most 2 decimals, e.g. 799.50' }),
  payment_method: paymentMethodSchema,
  payment_date: z.string().min(1, 'Payment date is required'),
  transaction_reference: z.string().max(255, 'The reference is too long. Use at most 255 characters').nullable().optional(),
  notes: z.string().nullable().optional(),
});
export type PaymentFormValues = z.infer<typeof paymentFormSchema>;

// Patient Document Form Schema
export const patientDocumentFormSchema = z.object({
  patient_id: z.string().min(1, 'Patient ID is required'),
  uploaded_by: z.string().nullable().optional(),
  treatment_id: z.string().nullable().optional(),
  label: z.string().trim().min(1, 'Document label is required').max(255, 'Use at most 255 characters for the label'),
  category: documentCategorySchema,
  notes: z.string(),
});
export type PatientDocumentFormValues = z.infer<typeof patientDocumentFormSchema>;
