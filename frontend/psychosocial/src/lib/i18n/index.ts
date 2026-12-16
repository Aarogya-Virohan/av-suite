/*
 * The languages a patient can read the public pages in.
 *
 * To add one: write ./<code>.ts with the keys of ./en.ts (it may leave any out),
 * add it to DICTIONARIES and LANGUAGES below. The toggle, the browser default
 * and the WhatsApp texts pick it up from here. The backend has its own
 * dictionary for the texts it serves (backend/app/i18n).
 */
import { formatDate, formatDateTime } from '../format';
import { en, type MessageKey, type Messages } from './en';
import { hi } from './hi';

export type { MessageKey } from './en';

export const LANGUAGES = [
  { code: 'en', name: 'English' },
  { code: 'hi', name: 'हिन्दी' },
] as const;

export type Lang = (typeof LANGUAGES)[number]['code'];
export const DEFAULT_LANG: Lang = 'en';

const DICTIONARIES: Record<Lang, Partial<Messages>> = { en, hi };

/** "hi", "hi-IN", "HI" -> "hi" when we have that language; otherwise null. */
export function supportedLang(code: string | null | undefined): Lang | null {
  if (!code) return null;
  const primary = code.trim().toLowerCase().replace('_', '-').split('-')[0];
  return LANGUAGES.find((l) => l.code === primary)?.code ?? null;
}

/** The first of the browser's languages that we have, else null. */
export function browserLang(languages: readonly string[] | undefined): Lang | null {
  for (const tag of languages ?? []) {
    const found = supportedLang(tag);
    if (found) return found;
  }
  return null;
}

/** Text for a key. A key missing (or blank) in the language shows in English. */
export function t(lang: Lang | string | null | undefined, key: MessageKey, vars?: Record<string, string | number>): string {
  const code = supportedLang(lang) ?? DEFAULT_LANG;
  const own = DICTIONARIES[code][key];
  const text = own !== undefined && own.trim() !== '' ? own : en[key];
  return vars ? fill(text, vars) : text;
}

export function fill(text: string, vars: Record<string, string | number>): string {
  return text.replace(/\{(\w+)\}/g, (whole, name: string) => (name in vars ? String(vars[name]) : whole));
}

/** Splits a text at "{name}" so the page can put an element (a link, bold text) there. */
export function around(text: string, name: string): [string, string] {
  const at = text.indexOf(`{${name}}`);
  return at === -1 ? [text, ''] : [text.slice(0, at), text.slice(at + name.length + 2)];
}

/** Dates in the patient's language. English is the format staff and patients already saw. */
export function dateText(lang: Lang, value: string | null | undefined, withTime = false): string {
  if (lang === 'en') return withTime ? formatDateTime(value) : formatDate(value);
  if (!value) return '';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return '';
  const options: Intl.DateTimeFormatOptions = withTime
    ? { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' }
    : { day: 'numeric', month: 'short', year: 'numeric' };
  return new Intl.DateTimeFormat(`${lang}-IN`, options).format(d);
}
