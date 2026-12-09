/**
 * The patient the CRM opened the Exercise Library for (?patient_id=...), like
 * Posture's POS-2: the patient is loaded, chosen for the prescription and
 * locked.
 */

export const PATIENT_PARAM = 'patient_id';
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** A patient id from a query string, or null when missing or not an id. */
export function patientFromSearch(search: string): string | null {
  const value = new URLSearchParams(search).get(PATIENT_PARAM);
  return value && UUID.test(value) ? value : null;
}

/**
 * The linked patient of this page. It lives in the address, so a reload and
 * the login round trip (which keeps the whole address as ?next=) bring it back.
 * Nothing is stored: opening the library from the CRM menu later, without a
 * patient, never inherits an old one.
 */
export function resolveLockedPatient(): string | null {
  if (typeof window === 'undefined') return null;
  return patientFromSearch(window.location.search);
}

/**
 * Standalone login (no hub): the full address, with patient_id and return,
 * goes along as ?next= so the library opens on the same patient afterwards.
 * Hub mode uses redirectToHubLogin, which already keeps the whole address.
 */
export function loginPathFor(here: string): string {
  return `/login?next=${encodeURIComponent(here)}`;
}

/** Only a path inside this app may follow the login; anything else goes to the library home. */
export function safeLoginNext(value: string | null): string {
  if (!value || !value.startsWith('/') || value.startsWith('//') || value.startsWith('/\\')) return '/';
  if (value === '/login' || value.startsWith('/login/') || value.startsWith('/login?')) return '/';
  return value;
}
