/*
 * The languages of the public patient form.
 *
 * English is built in (./en/booking.json). Every other language comes from the
 * backend (registry + one JSON file per language and area, see
 * backend/app/i18n), so adding a language needs no change here. A key a
 * language lacks shows English.
 */
import { useEffect, useMemo } from 'react';
import { AGE_DOB_MISMATCH } from '../../features/patients/ageDob';
import { AGE_OR_DOB_MISSING, NAME_NOT_ENGLISH } from '../schemas';
import { INVALID_PHONE_MESSAGE } from '../phone';
import { REFERRAL_OPTIONS } from '../../features/patients/referral';
import enBooking from './en/booking.json';
import {
  DEFAULT_LANG,
  languageInfo,
  loadRegistry,
  registerEnglish,
  text,
  textPlural,
  useI18nRevision,
  usePageLanguage,
} from './runtime';
import type { Dictionary, PatientDocumentCategory } from './dictionary';

registerEnglish(enBooking);

export type { Dictionary, PatientDocumentCategory } from './dictionary';
export { loadRegistry, loadTexts, offeredLanguages, supportedLang, DEFAULT_LANG } from './runtime';

export const DEFAULT_LANGUAGE = DEFAULT_LANG;
const AREAS = ['booking'] as const;
const STORAGE_KEY = 'av-patient-language';

/** The language of the booking page (see usePageLanguage). */
export function useBookingLanguage() {
  return usePageLanguage(STORAGE_KEY, AREAS);
}

const ERROR_IDS: Record<string, string> = {
  'First name is required': 'first_name_required',
  'Last name is required': 'last_name_required',
  [NAME_NOT_ENGLISH]: 'name_not_english',
  'Chief complaint is required': 'complaint_required',
  'Age must be a whole number from 0 to 130': 'age_invalid',
  [AGE_DOB_MISMATCH]: 'age_dob_mismatch',
  [AGE_OR_DOB_MISSING]: 'age_or_dob_missing',
  'Enter a valid date of birth.': 'dob_enter_valid',
  'Date of birth cannot be in the future.': 'dob_future',
  'Date of birth is not valid.': 'dob_not_valid',
  [INVALID_PHONE_MESSAGE]: 'phone_invalid',
};

const REFERRAL_IDS: Record<string, string> = {
  'Google search': 'google_search',
  'AI search (ChatGPT, Gemini etc.)': 'ai_search',
  'Walk-in': 'walk_in',
  'Friend or family': 'friend_or_family',
  'Doctor referral': 'doctor_referral',
  'Previous treatment': 'previous_treatment',
  'Practo / Justdial / other app': 'practo_justdial',
  'Social media': 'social_media',
};

/** The typed dictionary of one language, built from its flat texts (English per missing key). */
export function dictionary(code: string | null | undefined): Dictionary {
  const info = languageInfo(code);
  const lang = info?.code ?? DEFAULT_LANG;
  const s = (key: string) => text(lang, key);
  const errors: Record<string, string> = {};
  for (const [message, id] of Object.entries(ERROR_IDS)) errors[message] = s(`fields.errors.${id}`);
  const referralOptions: Record<string, string> = {};
  for (const label of REFERRAL_OPTIONS) referralOptions[label] = s(`fields.referralOptions.${REFERRAL_IDS[label]}`);

  return {
    code: lang,
    name: info?.name ?? 'English',
    staffName: info?.english_name ?? 'English',
    title: s('title'),
    languageLabel: s('languageLabel'),
    loading: s('loading'),
    unavailable: s('unavailable'),
    loadFailed: s('loadFailed'),
    tryAgain: s('tryAgain'),
    intro: s('intro'),
    fields: {
      aboutSection: s('fields.aboutSection'),
      contactSection: s('fields.contactSection'),
      firstName: s('fields.firstName'),
      firstNamePlaceholder: s('fields.firstNamePlaceholder'),
      lastName: s('fields.lastName'),
      lastNamePlaceholder: s('fields.lastNamePlaceholder'),
      nameHint: s('fields.nameHint'),
      age: s('fields.age'),
      agePlaceholder: s('fields.agePlaceholder'),
      dob: s('fields.dob'),
      ageHint: s('fields.ageHint'),
      ageDobMissing: s('fields.ageDobMissing'),
      gender: s('fields.gender'),
      genderNone: s('fields.genderNone'),
      male: s('fields.male'),
      female: s('fields.female'),
      otherGender: s('fields.otherGender'),
      complaint: s('fields.complaint'),
      complaintPlaceholder: s('fields.complaintPlaceholder'),
      phone: s('fields.phone'),
      referralLabel: s('fields.referralLabel'),
      referralChoose: s('fields.referralChoose'),
      referralOther: s('fields.referralOther'),
      referralOtherLabel: s('fields.referralOtherLabel'),
      referralOtherPlaceholder: s('fields.referralOtherPlaceholder'),
      referralOptions,
      phoneInput: {
        countryCode: s('fields.phoneInput.countryCode'),
        number: s('fields.phoneInput.number'),
        otherCountry: s('fields.phoneInput.otherCountry'),
        valid: s('fields.phoneInput.valid'),
        invalid: s('fields.phoneInput.invalid'),
      },
      errors,
    },
    documents: {
      title: s('documents.title'),
      help: s('documents.help'),
      add: s('documents.add'),
      addAnother: s('documents.addAnother'),
      takeOut: s('documents.takeOut'),
      takeOutLabel: (name) => textPlural(lang, 'documents.takeOutLabel', 1, { name }),
      categoryFor: (name) => textPlural(lang, 'documents.categoryFor', 1, { name }),
      tooMany: (max) => textPlural(lang, 'documents.tooMany', max, { max }),
      unsupported: (name) => textPlural(lang, 'documents.unsupported', 1, { name }),
      empty: (name) => textPlural(lang, 'documents.empty', 1, { name }),
      tooLarge: (name) => textPlural(lang, 'documents.tooLarge', 1, { name }),
    },
    categories: {
      medical_report: s('categories.medical_report'),
      x_ray_scan: s('categories.x_ray_scan'),
      lab_result: s('categories.lab_result'),
      prescription: s('categories.prescription'),
      id_proof: s('categories.id_proof'),
    } satisfies Record<PatientDocumentCategory, string>,
    visitSection: s('visitSection'),
    visitHelp: s('visitHelp'),
    preferredDate: s('preferredDate'),
    preferredTime: s('preferredTime'),
    anyTime: s('anyTime'),
    clock: {
      title: s('clock.title'),
      hint: s('clock.hint'),
      hour: s('clock.hour'),
      minute: s('clock.minute'),
      am: s('clock.am'),
      pm: s('clock.pm'),
      hourOption: (hour) => textPlural(lang, 'clock.hourOption', hour, { hour }),
      minuteOption: (minute) => textPlural(lang, 'clock.minuteOption', minute, { minute }),
      set: s('clock.set'),
      cancel: s('clock.cancel'),
    },
    consent: s('consent'),
    consentMissing: s('consentMissing'),
    submit: s('submit'),
    sending: s('sending'),
    checkFields: s('checkFields'),
    securityCheck: s('securityCheck'),
    thankYou: s('thankYou'),
    successWithDate: s('successWithDate'),
    successNoDate: s('successNoDate'),
    sendAnother: s('sendAnother'),
    errors: {
      tooMany: s('errors.tooMany'),
      tooLarge: s('errors.tooLarge'),
      badFile: s('errors.badFile'),
      storage: s('errors.storage'),
      details: s('errors.details'),
      generic: s('errors.generic'),
    },
  };
}

/** The dictionary of a language, rebuilt when texts or the registry change. */
export function useDictionary(code: string): Dictionary {
  const revision = useI18nRevision();
  // eslint-disable-next-line react-hooks/exhaustive-deps
  return useMemo(() => dictionary(code), [code, revision]);
}

/** Staff screens call this so the names of the patients' languages are known (the screens stay English). */
export function useStaffLanguageNames() {
  useI18nRevision();
  useEffect(() => {
    void loadRegistry();
  }, []);
}

/** The language name staff see; nothing for requests made before it was asked. */
export function staffLanguageName(code: string | null | undefined): string | null {
  const info = languageInfo(code);
  if (info) return info.english_name;
  return null;
}
