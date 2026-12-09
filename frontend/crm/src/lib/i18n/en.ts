/*
 * Patient-facing words in English. This file also defines the shape every other
 * language follows: copy it, translate it, and add one line in ./index.ts.
 */
import type { PatientFieldsCopy } from '../../features/patients/patientFieldsCopy';
import type { ClockCopy } from '../../features/booking/ClockTimePicker';
import type { DocumentPickerCopy } from '../../features/patients/components/NewPatientDocuments';
import { AGE_DOB_MISMATCH } from '../../features/patients/ageDob';
import { AGE_OR_DOB_MISSING, NAME_NOT_ENGLISH } from '../schemas';
import { INVALID_PHONE_MESSAGE } from '../phone';

export type PatientDocumentCategory = 'medical_report' | 'x_ray_scan' | 'lab_result' | 'prescription' | 'id_proof';

export interface Dictionary {
  code: string;
  /** The language's own name, shown on the toggle. */
  name: string;
  /** What staff see in the queue. */
  staffName: string;
  title: string;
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

export const en: Dictionary = {
  code: 'en',
  name: 'English',
  staffName: 'English',
  title: 'Book a visit',
  loading: 'Loading…',
  unavailable: 'This form is not available right now.',
  loadFailed: 'We could not load this page. Please try again in a moment.',
  tryAgain: 'Try again',
  intro: 'Fill in your details. Fields marked * are needed.',
  fields: {
    aboutSection: 'About you',
    contactSection: 'Contact',
    firstName: 'First name *',
    firstNamePlaceholder: 'Rajesh',
    lastName: 'Last name *',
    lastNamePlaceholder: 'Kumar',
    nameHint: 'Please write your name in English letters.',
    age: 'Age (years)',
    agePlaceholder: 'e.g. 42',
    dob: 'Date of birth',
    ageHint: 'Enter your age or your date of birth. At least one is needed.',
    ageDobMissing: 'Enter your age or your date of birth',
    gender: 'Gender',
    genderNone: 'Prefer not to say',
    male: 'Male',
    female: 'Female',
    otherGender: 'Other',
    complaint: 'What is troubling you? *',
    complaintPlaceholder: 'e.g. Lower back pain while sitting for long',
    phone: 'Phone number *',
    referralLabel: 'How did you hear about us?',
    referralChoose: 'Choose one',
    referralOther: 'Other',
    referralOtherLabel: 'Where you heard about us',
    referralOtherPlaceholder: 'Tell us where you heard about us',
    referralOptions: {},
    phoneInput: {
      countryCode: 'Country code',
      number: 'Phone number',
      otherCountry: 'Other',
      valid: 'Phone number looks right',
      invalid: INVALID_PHONE_MESSAGE,
    },
    errors: {
      'First name is required': 'Please enter your first name',
      'Last name is required': 'Please enter your last name',
      [NAME_NOT_ENGLISH]: 'Please write your name in English letters',
      'Chief complaint is required': 'Please tell us what is troubling you',
      'Age must be a whole number from 0 to 130': 'Age must be a whole number from 0 to 130',
      [AGE_DOB_MISMATCH]: 'Age and date of birth do not match.',
      [AGE_OR_DOB_MISSING]: 'Enter your age or your date of birth',
      'Enter a valid date of birth.': 'Enter a valid date of birth.',
      'Date of birth cannot be in the future.': 'Date of birth cannot be in the future.',
      'Date of birth is not valid.': 'Please check the date of birth.',
      [INVALID_PHONE_MESSAGE]: INVALID_PHONE_MESSAGE,
    },
  },
  documents: {
    title: 'Documents (optional)',
    help: 'Photos or PDF, up to 10 MB each, at most 5 files.',
    add: 'Add reports or photos',
    addAnother: 'Add another document',
    takeOut: 'Remove',
    takeOutLabel: (name) => `Remove ${name}`,
    categoryFor: (name) => `Type of ${name}`,
    tooMany: (max) => `You can add up to ${max} files.`,
    unsupported: (name) => `${name} is not a photo or PDF.`,
    empty: (name) => `${name} is empty. Please choose another file.`,
    tooLarge: (name) => `${name} is larger than 10 MB.`,
  },
  categories: {
    medical_report: 'Medical report',
    x_ray_scan: 'X-ray or scan',
    lab_result: 'Lab test',
    prescription: 'Previous prescription',
    id_proof: 'ID proof',
  },
  visitSection: 'Preferred visit time (optional)',
  visitHelp: 'Leave this empty if you would like the clinic to contact you.',
  preferredDate: 'Preferred date',
  preferredTime: 'Preferred time',
  anyTime: 'Any time',
  clock: {
    title: 'Choose a time',
    hint: 'Touch the clock, or type the time.',
    hour: 'Hour',
    minute: 'Minute',
    am: 'AM',
    pm: 'PM',
    hourOption: (hour) => `${hour} o'clock`,
    minuteOption: (minute) => `${minute} minutes`,
    set: 'Set time',
    cancel: 'Cancel',
  },
  consent: 'I agree that the clinic can use these details for my care.',
  consentMissing: 'Please tick this box to send the form.',
  submit: 'Send to clinic',
  sending: 'Sending…',
  checkFields: 'Please check the highlighted fields.',
  securityCheck: 'Please complete the security check.',
  thankYou: 'Thank you',
  successWithDate: 'The clinic will confirm your visit.',
  successNoDate: 'The clinic will contact you to fix a time.',
  sendAnother: 'Fill the form for another person',
  errors: {
    tooMany: 'We have received many forms just now. Please wait a few minutes and try again.',
    tooLarge: 'The files are too large. Please add smaller files.',
    badFile: 'Please choose a photo or a PDF file.',
    storage: 'We could not save your documents. Please try again.',
    details: 'Please check your details and try again.',
    generic: 'We could not send the form. Please try again.',
  },
};
