/*
 * The languages patients can choose. To add one: write ./<code>.ts with the
 * shape of ./en.ts and add it to DICTIONARIES. The toggle, the browser default
 * and the staff queue pick it up from here.
 */
import { en, type Dictionary } from './en';
import { hi } from './hi';

export type { Dictionary, PatientDocumentCategory } from './en';

export const DICTIONARIES: Dictionary[] = [en, hi];
export const DEFAULT_LANGUAGE = en.code;

export function dictionary(code: string | null | undefined): Dictionary {
  return DICTIONARIES.find((d) => d.code === code) ?? en;
}

/** The first of the browser's languages that we have, else English. */
export function preferredLanguage(languages: readonly string[]): string {
  for (const tag of languages) {
    const code = tag.toLowerCase().split('-')[0];
    if (DICTIONARIES.some((d) => d.code === code)) return code;
  }
  return DEFAULT_LANGUAGE;
}

/** The language name staff see; nothing for requests made before it was asked. */
export function staffLanguageName(code: string | null | undefined): string | null {
  return DICTIONARIES.find((d) => d.code === code)?.staffName ?? null;
}
