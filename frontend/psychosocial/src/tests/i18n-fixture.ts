import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { testing, type LanguageInfo } from '@/lib/i18n/runtime';

/** The backend files are the one source of the texts; tests read them from there. */
const ROOT = resolve(__dirname, '../../../../backend/app/i18n');

export const registryFile = JSON.parse(readFileSync(resolve(ROOT, 'registry.json'), 'utf8')) as {
  areas: string[];
  languages: LanguageInfo[];
};

export function localeFile(code: string, area: string): Record<string, string> {
  return JSON.parse(readFileSync(resolve(ROOT, 'locales', code, `${area}.json`), 'utf8'));
}

/** Puts the registry (English and Hindi, whatever the registry says is live) and Hindi's texts in memory. */
export function installHindi(extra: LanguageInfo[] = []) {
  testing.reset();
  testing.setRegistry([...registryFile.languages.filter((l) => l.code === 'en' || l.code === 'hi'), ...extra]);
  for (const area of ['screener', 'report', 'whatsapp']) testing.setTexts('hi', area, localeFile('hi', area));
}

export const hi = (key: string): string => {
  for (const area of ['screener', 'report', 'whatsapp']) {
    const v = localeFile('hi', area)[key];
    if (v !== undefined) return v;
  }
  throw new Error(`no Hindi key ${key}`);
};
