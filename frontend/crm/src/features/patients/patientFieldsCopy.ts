/*
 * Every word the shared patient fields show. Add Patient and Edit Patient use
 * STAFF_FIELDS_COPY; the public patient form passes the same shape in the
 * patient's language (lib/i18n). The fields themselves live in one place:
 * components/PatientFormFields.tsx.
 */
import { AGE_OR_DOB_MISSING } from '../../lib/schemas';
import { INVALID_PHONE_MESSAGE } from '../../lib/phone';
import type { ReferralOption } from './referral';

export interface PhoneCopy {
  countryCode: string;
  number: string;
  otherCountry: string;
  valid: string;
  invalid: string;
}

export interface PatientFieldsCopy {
  aboutSection: string;
  contactSection: string;
  firstName: string;
  firstNamePlaceholder: string;
  lastName: string;
  lastNamePlaceholder: string;
  /** Shown under the names; empty for staff. */
  nameHint: string;
  age: string;
  agePlaceholder: string;
  dob: string;
  ageHint: string;
  ageDobMissing: string;
  gender: string;
  genderNone: string;
  male: string;
  female: string;
  otherGender: string;
  complaint: string;
  complaintPlaceholder: string;
  phone: string;
  referralLabel: string;
  referralChoose: string;
  referralOther: string;
  referralOtherLabel: string;
  referralOtherPlaceholder: string;
  /** Shown names for the stored referral values; a missing one shows the stored value. */
  referralOptions: Partial<Record<ReferralOption, string>>;
  phoneInput: PhoneCopy;
  /** Form messages (as the shared schema words them) in the shown language. */
  errors: Record<string, string>;
}

export const STAFF_PHONE_COPY: PhoneCopy = {
  countryCode: 'Country code',
  number: 'Phone number',
  otherCountry: 'Other',
  valid: 'Valid phone number',
  invalid: INVALID_PHONE_MESSAGE,
};

export const STAFF_FIELDS_COPY: PatientFieldsCopy = {
  aboutSection: 'Demographics',
  contactSection: 'Contact & Source',
  firstName: 'First Name *',
  firstNamePlaceholder: 'Rajesh',
  lastName: 'Last Name *',
  lastNamePlaceholder: 'Kumar',
  nameHint: '',
  age: 'Age (years)',
  agePlaceholder: 'e.g. 42',
  dob: 'Date of Birth',
  ageHint: 'Enter the age or the date of birth. At least one is required.',
  ageDobMissing: AGE_OR_DOB_MISSING,
  gender: 'Gender',
  genderNone: 'Not specified',
  male: 'Male',
  female: 'Female',
  otherGender: 'Other',
  complaint: 'Chief Complaint *',
  complaintPlaceholder: 'e.g. Lower back pain during prolonged sitting',
  phone: 'Phone Number *',
  referralLabel: 'Referral Source',
  referralChoose: 'Select source…',
  referralOther: 'Other',
  referralOtherLabel: 'Other referral source',
  referralOtherPlaceholder: 'Where did the patient hear about us?',
  referralOptions: {},
  phoneInput: STAFF_PHONE_COPY,
  errors: {},
};
