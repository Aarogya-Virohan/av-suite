/*
 * Age or date of birth for a new patient (CRM batch 2, same rule as #87 patient
 * create): one of the two is required. The server checks the same thing; this
 * only gives the answer before the request is sent.
 */

export const AGE_OR_DOB_REQUIRED = 'Enter the age or the date of birth.';

export interface AgeDobBody {
  age?: number;
  date_of_birth?: string;
}

/** Error text for the two field values, or null when they are acceptable. */
export function ageDobError(age: string, dob: string, today: Date = new Date()): string | null {
  const ageText = age.trim();
  const dobText = dob.trim();
  if (!ageText && !dobText) return AGE_OR_DOB_REQUIRED;
  if (ageText) {
    if (!/^\d{1,3}$/.test(ageText) || Number(ageText) > 130) return 'Age must be a whole number from 0 to 130.';
  }
  if (dobText) {
    const parsed = new Date(`${dobText}T00:00:00`);
    if (Number.isNaN(parsed.getTime())) return 'Enter a valid date of birth.';
    if (parsed.getTime() > today.getTime()) return 'Date of birth cannot be in the future.';
    if (parsed.getFullYear() < today.getFullYear() - 130) return 'Date of birth is not valid.';
  }
  return null;
}

/** Request body from the two field values (call only after ageDobError returned null). */
export function ageDobBody(age: string, dob: string): AgeDobBody {
  const body: AgeDobBody = {};
  if (age.trim()) body.age = Number(age.trim());
  if (dob.trim()) body.date_of_birth = dob.trim();
  return body;
}

/** True when a server error says the age or date of birth is missing. */
export function isAgeDobMissingMessage(message: unknown): boolean {
  return typeof message === 'string' && message.toLowerCase().includes('age or date of birth is required');
}
