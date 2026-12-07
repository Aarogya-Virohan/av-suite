// A new patient needs an age or a date of birth. This is the backend rule
// (PatientCreate in backend/app/schemas/patient.py); the checks here are the
// same ones, so the form answers before the request is sent.

export const MAX_PATIENT_AGE = 130;
export const AGE_OR_DOB_HELP = "Enter the age or the date of birth. At least one is required.";
export const AGE_OR_DOB_REQUIRED = "Enter the age or the date of birth.";

export interface AgeDobErrors {
  age?: string;
  dob?: string;
  /** Neither field is filled. */
  missing?: string;
}

/** Today as YYYY-MM-DD in India (IST, no daylight saving), the date the server compares against. */
export const clinicToday = (now: Date = new Date()) =>
  new Date(now.getTime() + 330 * 60_000).toISOString().slice(0, 10);

export function ageDobErrors(age: string, dob: string, now: Date = new Date()): AgeDobErrors {
  const ageText = age.trim();
  const errors: AgeDobErrors = {};
  if (!ageText && !dob) return { missing: AGE_OR_DOB_REQUIRED };
  if (ageText && (!/^\d+$/.test(ageText) || Number(ageText) > MAX_PATIENT_AGE)) {
    errors.age = `Age must be a whole number from 0 to ${MAX_PATIENT_AGE}.`;
  }
  if (dob) {
    const today = clinicToday(now);
    if (!/^\d{4}-\d{2}-\d{2}$/.test(dob)) errors.dob = "Enter a valid date of birth.";
    else if (dob > today) errors.dob = "Date of birth cannot be in the future.";
    else if (Number(dob.slice(0, 4)) < Number(today.slice(0, 4)) - MAX_PATIENT_AGE) {
      errors.dob = "Date of birth is not valid.";
    }
  }
  return errors;
}

export const hasAgeDobError = (errors: AgeDobErrors) => !!(errors.age || errors.dob || errors.missing);

/** The two values as the API takes them (blank fields are left out). */
export function ageDobBody(age: string, dob: string): { age?: number; date_of_birth?: string } {
  return {
    ...(age.trim() ? { age: Number(age.trim()) } : {}),
    ...(dob ? { date_of_birth: dob } : {}),
  };
}
