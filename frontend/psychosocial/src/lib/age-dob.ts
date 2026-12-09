// A new patient needs an age or a date of birth. This is the backend rule
// (PatientCreate in backend/app/schemas/patient.py); the checks here are the
// same ones, so the form answers before the request is sent.

export const MAX_PATIENT_AGE = 130;
export const AGE_OR_DOB_HELP = 'Enter the age or the date of birth. At least one is required.';
export const AGE_OR_DOB_REQUIRED = 'Enter the age or the date of birth.';
/** Both given, and the date of birth gives an age more than a year from the one typed (same as the API). */
export const AGE_DOB_MISMATCH = 'Age and date of birth do not match.';
const MAX_AGE_DIFFERENCE = 1;

export interface AgeDobErrors {
  age?: string;
  dob?: string;
  /** Neither field is filled. */
  missing?: string;
  /** Both are filled and do not match. */
  mismatch?: string;
}

/** Today as YYYY-MM-DD in India (IST, no daylight saving), the date the server compares against. */
export const clinicToday = (now: Date = new Date()) =>
  new Date(now.getTime() + 330 * 60_000).toISOString().slice(0, 10);

/** Whole years on today's date in India, or null for text that is not a date of birth that has happened. */
export function ageFromDob(dob: string | null | undefined, now: Date = new Date()): number | null {
  const text = (dob ?? '').trim();
  if (!/^\d{4}-\d{2}-\d{2}$/.test(text) || Number.isNaN(new Date(`${text}T00:00:00Z`).getTime())) return null;
  const today = clinicToday(now);
  if (text > today) return null;
  const years = Number(today.slice(0, 4)) - Number(text.slice(0, 4));
  return today.slice(5) < text.slice(5) ? years - 1 : years;
}

/** The one age to show: from the date of birth when there is one, else the stored age. */
export function currentAge(age: number | string | null | undefined, dob: string | null | undefined, now: Date = new Date()): number | null {
  const fromDob = ageFromDob(dob, now);
  if (fromDob !== null) return fromDob;
  const text = String(age ?? '').trim();
  return /^\d+$/.test(text) ? Number(text) : null;
}

/** False only when both are given and they are more than a year apart. */
export function dobMatchesAge(age: number | string | null | undefined, dob: string | null | undefined, now: Date = new Date()): boolean {
  const text = String(age ?? '').trim();
  const fromDob = ageFromDob(dob, now);
  if (!/^\d+$/.test(text) || fromDob === null) return true;
  return Math.abs(fromDob - Number(text)) <= MAX_AGE_DIFFERENCE;
}

/** What goes in the age field when a date of birth is chosen; null leaves the field as it is. */
export function ageFieldFor(dob: string | null | undefined, now: Date = new Date()): string | null {
  const years = ageFromDob(dob, now);
  return years === null || years > MAX_PATIENT_AGE ? null : String(years);
}

export function ageDobErrors(age: string, dob: string, now: Date = new Date()): AgeDobErrors {
  const ageText = age.trim();
  const errors: AgeDobErrors = {};
  if (!ageText && !dob) return { missing: AGE_OR_DOB_REQUIRED };
  if (ageText && (!/^\d+$/.test(ageText) || Number(ageText) > MAX_PATIENT_AGE)) {
    errors.age = `Age must be a whole number from 0 to ${MAX_PATIENT_AGE}.`;
  }
  if (dob) {
    const today = clinicToday(now);
    if (!/^\d{4}-\d{2}-\d{2}$/.test(dob)) errors.dob = 'Enter a valid date of birth.';
    else if (dob > today) errors.dob = 'Date of birth cannot be in the future.';
    else if (Number(dob.slice(0, 4)) < Number(today.slice(0, 4)) - MAX_PATIENT_AGE) {
      errors.dob = 'Date of birth is not valid.';
    }
  }
  if (!errors.age && !errors.dob && !dobMatchesAge(ageText, dob, now)) errors.mismatch = AGE_DOB_MISMATCH;
  return errors;
}

export const hasAgeDobError = (errors: AgeDobErrors) => !!(errors.age || errors.dob || errors.missing || errors.mismatch);

/** The two values as the API takes them (blank fields are left out). */
export function ageDobBody(age: string, dob: string): { age?: number; date_of_birth?: string } {
  return {
    ...(age.trim() ? { age: Number(age.trim()) } : {}),
    ...(dob ? { date_of_birth: dob } : {}),
  };
}
