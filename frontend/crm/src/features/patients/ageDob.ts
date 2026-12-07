/*
 * Age or date of birth for a new patient (CRM batch 2, same rule as #87 patient
 * create): one of the two is required. The server checks the same thing; this
 * only gives the answer before the request is sent.
 */

import { clinicToday } from '../../lib/datetime';

export const AGE_OR_DOB_REQUIRED = 'Enter the age or the date of birth.';

export interface AgeDobBody {
  age?: number;
  date_of_birth?: string;
}

export const MAX_AGE = 130;

/** Same date of birth checks as the server, against today's date in IST. */
export function dobError(dob: string, now: Date = new Date()): string | null {
  const text = dob.trim();
  if (!text) return null;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(text) || Number.isNaN(new Date(`${text}T00:00:00Z`).getTime())) {
    return 'Enter a valid date of birth.';
  }
  const today = clinicToday(now);
  if (text > today) return 'Date of birth cannot be in the future.';
  if (Number(text.slice(0, 4)) < Number(today.slice(0, 4)) - MAX_AGE) return 'Date of birth is not valid.';
  return null;
}

/** Error text for the two field values, or null when they are acceptable. */
export function ageDobError(age: string, dob: string, now: Date = new Date()): string | null {
  const ageText = age.trim();
  if (!ageText && !dob.trim()) return AGE_OR_DOB_REQUIRED;
  if (ageText && (!/^\d{1,3}$/.test(ageText) || Number(ageText) > MAX_AGE)) {
    return 'Age must be a whole number from 0 to 130.';
  }
  return dobError(dob, now);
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
