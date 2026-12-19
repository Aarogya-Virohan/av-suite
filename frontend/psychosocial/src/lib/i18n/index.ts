/*
 * The languages a patient can read the public pages in.
 *
 * English is built in (./en/*.json). Every other language comes from the backend
 * (registry + one JSON file per language and area, see backend/app/i18n), so
 * adding a language needs no change here. A key a language lacks shows English.
 */
import { formatDate, formatDateTime } from '../format';
import enScreener from './en/screener.json';
import enReport from './en/report.json';
import enWhatsapp from './en/whatsapp.json';
import {
  DEFAULT_LANG,
  formatWithRegistry,
  registerEnglish,
  text,
  textPlural,
  type Vars,
} from './runtime';

registerEnglish(enScreener);
registerEnglish(enReport);
registerEnglish(enWhatsapp);

export {
  DEFAULT_LANG,
  around,
  fill,
  languageInfo,
  loadRegistry,
  loadTexts,
  offeredLanguages,
  supportedLang,
  useI18nRevision,
} from './runtime';
export type { LanguageInfo } from './runtime';

export type MessageKey = keyof typeof enScreener | keyof typeof enReport | keyof typeof enWhatsapp;
/** "intro.questions" for the texts "intro.questions.one", ".few", ".other" ... */
export type PluralKey = Extract<MessageKey, `${string}.other`> extends `${infer Base}.other` ? Base : never;
export type Lang = string;

/** Areas the patient pages need. The WhatsApp area is loaded on the staff screens that send a message. */
export const PAGE_AREAS = ['screener', 'report'] as const;
export const WHATSAPP_AREAS = ['whatsapp'] as const;

export function t(lang: Lang | null | undefined, key: MessageKey, vars?: Vars): string {
  return text(lang, key, vars);
}

/** Text whose wording depends on a number; ``count`` also fills "{count}". */
export function tp(lang: Lang | null | undefined, key: PluralKey, count: number, vars?: Vars): string {
  return textPlural(lang, key, count, vars);
}

/** Dates in the patient's language. English is the format staff and patients already saw. */
export function dateText(lang: Lang | null | undefined, value: string | null | undefined, withTime = false): string {
  if (!lang || lang === DEFAULT_LANG) return withTime ? formatDateTime(value) : formatDate(value);
  const options: Intl.DateTimeFormatOptions = withTime
    ? { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' }
    : { day: 'numeric', month: 'short', year: 'numeric' };
  return formatWithRegistry(lang, value, options);
}
