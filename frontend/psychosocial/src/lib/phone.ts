/**
 * One phone format for the whole CRM: E.164, for example +919876543210.
 *
 * Same rules as the API (backend/app/utils/phone.py): spaces, hyphens, brackets,
 * a 0 in front, a 91 in front or a +country code are all accepted; a number with
 * no country code is read as Indian. The API stores and searches E.164, so the
 * forms send E.164 and the screens show the readable form.
 */
import { parsePhoneNumberFromString, type CountryCode } from 'libphonenumber-js/max';

export const INVALID_PHONE_MESSAGE = 'Please enter a valid phone number.';
export const DEFAULT_COUNTRY: CountryCode = 'IN';

export type PhoneCountry = { code: CountryCode; dial: string; name: string };

/** India first (default). The list covers where clinics and their patients are likely to be. */
export const PHONE_COUNTRIES: PhoneCountry[] = [
  { code: 'IN', dial: '91', name: 'India' },
  { code: 'AE', dial: '971', name: 'United Arab Emirates' },
  { code: 'AU', dial: '61', name: 'Australia' },
  { code: 'BD', dial: '880', name: 'Bangladesh' },
  { code: 'BH', dial: '973', name: 'Bahrain' },
  { code: 'CA', dial: '1', name: 'Canada' },
  { code: 'DE', dial: '49', name: 'Germany' },
  { code: 'GB', dial: '44', name: 'United Kingdom' },
  { code: 'KW', dial: '965', name: 'Kuwait' },
  { code: 'LK', dial: '94', name: 'Sri Lanka' },
  { code: 'MY', dial: '60', name: 'Malaysia' },
  { code: 'NP', dial: '977', name: 'Nepal' },
  { code: 'NZ', dial: '64', name: 'New Zealand' },
  { code: 'OM', dial: '968', name: 'Oman' },
  { code: 'QA', dial: '974', name: 'Qatar' },
  { code: 'SA', dial: '966', name: 'Saudi Arabia' },
  { code: 'SG', dial: '65', name: 'Singapore' },
  { code: 'US', dial: '1', name: 'United States' },
  { code: 'ZA', dial: '27', name: 'South Africa' },
];

const NOISE = /[\s\-().]/g;

function clean(raw: string): string {
  let text = raw.trim().replace(NOISE, '');
  if (text.startsWith('00')) text = `+${text.slice(2)}`;
  return text;
}

/** E.164 form of a typed value, or null when it is not a valid number. */
export function normalizePhone(raw: string | null | undefined, country: CountryCode = DEFAULT_COUNTRY): string | null {
  if (raw == null) return null;
  const text = clean(String(raw));
  if (!text) return null;
  let parsed;
  if (text.startsWith('+')) {
    if (!/^\+\d+$/.test(text)) return null;
    parsed = parsePhoneNumberFromString(text);
  } else {
    if (!/^\d+$/.test(text)) return null;
    parsed =
      country === 'IN' && text.length === 12 && text.startsWith('91')
        ? parsePhoneNumberFromString(`+${text}`)
        : parsePhoneNumberFromString(text, country);
  }
  return parsed && parsed.isValid() ? parsed.number : null;
}

export function isValidPhone(raw: string | null | undefined, country: CountryCode = DEFAULT_COUNTRY): boolean {
  return normalizePhone(raw, country) !== null;
}

/** Readable form for screens, e.g. +91 98765 43210. Anything unreadable is shown as stored. */
export function displayPhone(phone: string | null | undefined): string {
  if (!phone) return '';
  const normalized = normalizePhone(phone);
  if (!normalized) return phone;
  return parsePhoneNumberFromString(normalized)?.formatInternational() ?? phone;
}

/** Digits only, country code included, for https://wa.me/<digits>. Null when there is no valid number. */
export function whatsappDigits(phone: string | null | undefined): string | null {
  const normalized = normalizePhone(phone);
  return normalized ? normalized.slice(1) : null;
}

/** Does a typed search match this number? Any way of typing the same number matches. */
export function phoneMatchesQuery(phone: string | null | undefined, query: string): boolean {
  if (!phone) return false;
  const q = query.trim();
  if (!q || !/^\+?[\d\s\-().]+$/.test(q)) return false;
  const exact = normalizePhone(q);
  const stored = normalizePhone(phone);
  if (exact && stored && exact === stored) return true;
  const digits = q.replace(/\D/g, '');
  const fragment = digits.length > 1 && digits.startsWith('0') ? digits.slice(1) : digits;
  return fragment.length > 0 && phone.replace(/\D/g, '').includes(fragment);
}

export const OTHER_COUNTRY = 'OTHER';
export type PhoneCountryChoice = CountryCode | typeof OTHER_COUNTRY;

/** Country and typed digits for an existing value (an old unreadable value is kept as typed, under India). */
export function splitPhone(value: string | null | undefined): { country: PhoneCountryChoice; national: string } {
  const text = (value ?? '').trim();
  if (!text) return { country: DEFAULT_COUNTRY, national: '' };
  const normalized = normalizePhone(text);
  if (normalized) {
    const parsed = parsePhoneNumberFromString(normalized);
    if (parsed?.country) {
      const known = PHONE_COUNTRIES.find((c) => c.dial === parsed.countryCallingCode && c.code === parsed.country);
      if (known) return { country: known.code, national: parsed.nationalNumber };
      const sameDial = PHONE_COUNTRIES.find((c) => c.dial === parsed.countryCallingCode);
      if (sameDial) return { country: sameDial.code, national: parsed.nationalNumber };
    }
    // A valid number from a country that is not in the list: shown whole, with its +code.
    return { country: OTHER_COUNTRY, national: normalized };
  }
  return { country: DEFAULT_COUNTRY, national: text };
}

/** Value to hold in the form: E.164 once valid, otherwise what was typed with the dial code in front. */
export function composePhone(country: PhoneCountryChoice, national: string): string {
  const digits = national.replace(/\D/g, '');
  if (!digits) return '';
  if (country === OTHER_COUNTRY || national.trim().startsWith('+') || national.trim().startsWith('00')) {
    return normalizePhone(national) ?? `+${digits.replace(/^00/, '')}`;
  }
  const dial = PHONE_COUNTRIES.find((c) => c.code === country)?.dial ?? '91';
  return normalizePhone(national, country) ?? `+${dial}${digits}`;
}

/** The country whose dial code starts these digits (longest code first), for a number typed or pasted with +. */
export function countryForDigits(digits: string): { country: PhoneCountry; rest: string } | null {
  const byLength = [...PHONE_COUNTRIES].sort((a, b) => b.dial.length - a.dial.length);
  const hit = byLength.find((c) => digits.startsWith(c.dial));
  return hit ? { country: hit, rest: digits.slice(hit.dial.length) } : null;
}
